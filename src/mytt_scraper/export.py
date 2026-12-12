"""Export the own TTR history for mytt-web (docs/plans/mytt-web.md).

Maps history events (from :class:`mytt_scraper.history.HistoryFetcher`) to the
PocketBase collections ``events``, ``matches`` and ``meta`` and either writes
them as JSON or upserts them into PocketBase.

PocketBase record ids are derived from the natural key (``pb_id``), so every
export is an idempotent upsert: re-running never creates duplicates.
"""

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from .config import OWN_PROFILE_ENDPOINT
from .history import HistoryFetcher, parse_history_blob
from .http_client import MyTTHttpClient, shared_client
from .statistics import fetch_ttr_summary

META_ID = "meta00000000000"  # the single meta record


def pb_id(key: str) -> str:
    """Deterministic 15-char PocketBase record id for a natural key."""
    return hashlib.sha1(key.encode()).hexdigest()[:15]


def pb_date(s: str | None) -> str | None:
    """mytt 'YYYY-MM-DD HH:MM:SS' (Berlin local) -> PocketBase datetime string.

    shortcut: local time is stored as if it were UTC; the app formats dates in
    UTC, so the shown day/time stays the one mytt shows. Fine for display only.
    """
    return f"{s}.000Z" if s else None


def season_of(day: str) -> str:
    """'2025-11-30 ...' -> '25/26' (season runs July to June)."""
    y, m = int(day[:4]), int(day[5:7])
    start = y if m >= 7 else y - 1
    return f"{start % 100:02d}/{(start + 1) % 100:02d}"


def _float_de(s: Any) -> float | None:
    """'0,6234' -> 0.6234; mytt sends decimals as German strings."""
    if s in (None, ""):
        return None
    return float(str(s).replace(",", "."))


def map_events(events: list[dict[str, Any]]) -> tuple[list[dict], list[dict]]:
    """History events -> (event rows, match rows) for PocketBase."""
    ev_rows: list[dict] = []
    m_rows: list[dict] = []
    for e in events:
        eid = str(e["event_id"])
        ev_rows.append(
            {
                "id": pb_id(f"event:{eid}"),
                "event_id": eid,
                "date": pb_date(e.get("event_date_time")),
                "name": e.get("event_name"),
                "type": e.get("type"),
                "ttr_before": e.get("ttr_before"),
                "ttr_after": e.get("ttr_after"),
                "expected_result": _float_de(e.get("expected_result")),
                "alteration_constant": e.get("alteration_constant"),
                "match_count": e.get("match_count"),
            }
        )
        seen: dict[str, int] = {}
        for m in e.get("match") or []:
            when = m.get("scheduled") or e.get("event_date_time")
            key = f"{eid}:{m.get('other_person_id')}:{when}"
            # same opponent twice at the same start time (tournament group + KO)
            n = seen[key] = seen.get(key, -1) + 1
            if n:
                key = f"{key}#{n}"
            # unplayed sets come as None or 0:0
            games = [
                [m[f"own_set{i}"], m[f"other_set{i}"]]
                for i in range(1, 8)
                if (m.get(f"own_set{i}") or 0) + (m.get(f"other_set{i}") or 0) > 0
            ]
            m_rows.append(
                {
                    "id": pb_id(f"match:{key}"),
                    "key": key,
                    "event_id": eid,
                    "date": pb_date(when),
                    "season": season_of(when),
                    "competition": e.get("event_name"),
                    "kind": m.get("type"),
                    "opponent_id": m.get("other_person_id"),
                    "opponent_name": m.get("other_person_name"),
                    "opponent_team": m.get("other_team_name"),
                    "opponent_ttr": m.get("other_ttr"),
                    "own_ttr": e.get("ttr_before"),
                    "expected": _float_de(m.get("expected_result")),
                    "won": (m.get("own_sets") or 0) > (m.get("other_sets") or 0),
                    "sets_own": m.get("own_sets"),
                    "sets_other": m.get("other_sets"),
                    "games": games,
                }
            )
    return ev_rows, m_rows


async def fetch_payload(
    since: date | None = None, client: MyTTHttpClient | None = None
) -> dict[str, Any]:
    """Fetch history (from ``since``, or the full career) + summary as a payload.

    The full career needs one extra request: the unfiltered profile lists every
    event (details only for recent ones), which gives the first event date.
    """
    client = client or shared_client()
    # first: one cheap API call that raises SessionExpired before any walking
    summary = await fetch_ttr_summary(client)
    if since is None:
        resp = await client.get(OWN_PROFILE_ENDPOINT, "own profile (career start)")
        if resp is None or resp.status_code != 200:
            raise RuntimeError("own profile fetch failed")
        all_events = parse_history_blob({}, resp.text).get("event") or []
        if not all_events:
            raise RuntimeError(
                "no TTR events in own profile — wrong account or payload changed"
            )
        since = min(date.fromisoformat(e["event_date_time"][:10]) for e in all_events)

    events = await HistoryFetcher(client).fetch(
        since.isoformat(), date.today().isoformat()
    )
    ev_rows, m_rows = map_events(events)
    latest = max(events, key=lambda e: e.get("event_date_time") or "", default=None)
    return {
        "since": since.isoformat(),
        "events": ev_rows,
        "matches": m_rows,
        "meta": {
            "id": META_ID,
            "synced_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.000Z"),
            "ttr": latest.get("ttr_after") if latest else None,
            "max_ttr": summary.max_ttr,
            "max_ttr_date": summary.max_ttr_date.strftime("%Y-%m-%d 00:00:00.000Z")
            if summary.max_ttr_date
            else None,
            "qttr_date": summary.qttr_date.strftime("%Y-%m-%d 00:00:00.000Z")
            if summary.qttr_date
            else None,
        },
    }


def write_json(payload: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1))


class PocketBase:
    """Minimal superuser client: auth, read meta, batch upsert."""

    def __init__(
        self, url: str, email: str, password: str, batch_size: int = 200
    ) -> None:
        import requests

        self.url = url.rstrip("/")
        self.batch_size = batch_size
        self.s = requests.Session()
        r = self.s.post(
            f"{self.url}/api/collections/_superusers/auth-with-password",
            json={"identity": email, "password": password},
            timeout=30,
        )
        r.raise_for_status()
        self.s.headers["Authorization"] = r.json()["token"]

    def last_sync(self) -> date | None:
        r = self.s.get(f"{self.url}/api/collections/meta/records/{META_ID}", timeout=30)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return date.fromisoformat(r.json()["synced_at"][:10])

    def upsert(self, collection: str, rows: list[dict]) -> int:
        for i in range(0, len(rows), self.batch_size):
            reqs = [
                {
                    "method": "PUT",
                    "url": f"/api/collections/{collection}/records",
                    "body": row,
                }
                for row in rows[i : i + self.batch_size]
            ]
            r = self.s.post(
                f"{self.url}/api/batch", json={"requests": reqs}, timeout=120
            )
            if r.status_code != 200:
                raise RuntimeError(
                    f"batch upsert into {collection} failed: {r.status_code} {r.text[:300]}"
                )
        return len(rows)

    def push(self, payload: dict[str, Any]) -> dict[str, int]:
        # meta last: a failed push never advances synced_at
        return {
            "events": self.upsert("events", payload["events"]),
            "matches": self.upsert("matches", payload["matches"]),
            "meta": self.upsert("meta", [payload["meta"]]),
        }


def incremental_since(last: date | None, buffer_days: int = 30) -> date | None:
    """Re-fetch a buffer before the last sync (late result entries); None = full."""
    return last - timedelta(days=buffer_days) if last else None
