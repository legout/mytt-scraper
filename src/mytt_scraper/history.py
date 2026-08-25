"""Full TTR-history fetching via windowed date-range queries.

The community endpoint embeds match details for at most ~20 matches per
payload. Without filters only the most recent ~24 matches are reachable —
but the endpoint accepts ``from``/``until`` date filters, and a narrow
window returns FULL coverage of its matches. This module walks the whole
requested period in windows, checks each window for truncation (embedded
match rows vs. the events' claimed ``match_count``), and **recursively
bisects** any incomplete window down to single days until every event
carries its full match list.

Verified live 2026-08-25:
- full year 2008: 29 claimed matches, only 19 embedded (PARTIAL)
- H1 2008: 13/13 embedded (FULL); H2 2008: 16/16 (FULL)
- dense stretches can exceed the cap even within a quarter -> bisection
  recovers them; a window containing exactly one event is always complete.
"""

import asyncio
import json
from datetime import date, timedelta
from typing import Any

from .config import HISTORY_ENDPOINT
from .http_client import MyTTHttpClient

# Initial walk step. Bisection handles any over-cap windows automatically.
DEFAULT_WINDOW_DAYS = 92

# A window embedding this many matches is at risk of hitting the cap;
# treat anything above it as suspicious unless counts add up.
EMBED_CAP = 20


def _parse_iso(d: str) -> date:
    return date.fromisoformat(d)


def even_windows(start: date, end: date, days: int) -> list[tuple[date, date]]:
    """Split [start, end] into consecutive windows of <= ``days`` days."""
    windows: list[tuple[date, date]] = []
    cur = start
    while cur <= end:
        win_end = min(end, cur + timedelta(days=days - 1))
        windows.append((cur, win_end))
        cur = win_end + timedelta(days=1)
    return windows


def bisect_windows(w_start: date, w_end: date) -> list[tuple[date, date]]:
    """Split a window in half (by day span). Single-day windows can't split."""
    if w_start == w_end:
        return []
    mid = w_start + (w_end - w_start) // 2
    return [(w_start, mid), (mid + timedelta(days=1), w_end)]


def parse_history_blob(data: dict[str, Any], remaining: str | None) -> dict[str, Any]:
    """Extract the deferred ``|data`` history blob from a multipart payload.

    Returns {"ttr": ..., "event": [...]} — or {} if absent.
    """
    if not remaining or "data:{" not in remaining:
        return {}
    blob_txt = remaining[remaining.find("data:{") + 5 :]
    try:
        blob, _ = json.JSONDecoder().raw_decode(blob_txt)
    except json.JSONDecodeError:
        return {}
    key = next((k for k in blob if k.endswith("|data")), None)
    if key is None:
        return {}
    hist = blob[key]
    return hist if isinstance(hist, dict) else {}


def window_complete(part: dict[str, Any]) -> bool:
    """True if every event in the blob carries its full embedded match list."""
    events = part.get("event", []) or []
    claimed = sum(e.get("match_count") or 0 for e in events)
    embedded = sum(len(e.get("match") or []) for e in events)
    # Events with match_count=0 legitimately have no match lists.
    return embedded >= claimed


def merge_histories(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge event lists from multiple windows, dedup by event_id,
    newest first (mytt's native order)."""
    seen: set[Any] = set()
    merged: list[dict[str, Any]] = []
    for part in parts:
        for ev in part.get("event", []) or []:
            eid = ev.get("event_id")
            if eid is None or eid in seen:
                continue
            seen.add(eid)
            merged.append(ev)
    return merged


class HistoryFetcher:
    """Windowed fetcher with recursive bisection on truncated windows."""

    def __init__(
        self,
        client: MyTTHttpClient | None = None,
        window_days: int = DEFAULT_WINDOW_DAYS,
        max_depth: int = 12,
        verbose: bool = True,
        cooldown_seconds: int = 30,
    ) -> None:
        self.client = client or MyTTHttpClient()
        self.window_days = window_days
        self.max_depth = max_depth
        self.verbose = verbose
        self.cooldown_seconds = cooldown_seconds
        self._events: dict[Any, dict[str, Any]] = {}

    async def _fetch_window(self, w_start: date, w_end: date) -> dict[str, Any]:
        """Fetch one window via the guarded client (captcha detection active).

        Retries with escalating cooldowns if mytt rate-limits mid-walk.
        Raises CaptchaBlocked only after retries are exhausted.
        """
        import asyncio

        from .http_client import CaptchaBlocked

        url = (
            f"{HISTORY_ENDPOINT}?show=everything&sub=history"
            f"&from={w_start.isoformat()}&until={w_end.isoformat()}"
            f"&_data=routes%2F%24"
        )
        last_error: Exception | None = None
        attempts = 0
        for attempt in range(3):
            attempts = attempt + 1
            try:
                resp = await self.client.request(
                    url, description=f"history {w_start}..{w_end}"
                )
                if resp is not None and resp.status_code == 200:
                    return parse_history_blob({}, resp.text)
                status = resp.status_code if resp is not None else "error"
                if status != 403:
                    raise RuntimeError(
                        f"history fetch {w_start}..{w_end} -> {status}"
                    )
                last_error = CaptchaBlocked(f"403 on {url}")
            except CaptchaBlocked as e:
                last_error = e

            cooldown = self.cooldown_seconds * (attempt + 1)
            print(f"  rate-limited on {w_start}..{w_end} — cooling down {cooldown}s...")
            await asyncio.sleep(cooldown)

        raise RuntimeError(
            f"history fetch {w_start}..{w_end} failed after "
            f"{attempts} attempts: {last_error}"
        )

    async def _fetch_window_complete(
        self, w_start: date, w_end: date, depth: int = 0
    ) -> None:
        """Fetch a window; if its match details are capped, bisect and retry."""
        part = await self._fetch_window(w_start, w_end)

        if window_complete(part) or depth >= self.max_depth:
            if depth >= self.max_depth and not window_complete(part):
                print(
                    f"⚠ max depth reached for {w_start}..{w_end}; "
                    "some match details may be missing"
                )
            self._absorb(part)
            return

        halves = bisect_windows(w_start, w_end)
        if self.verbose:
            events = part.get("event", []) or []
            claimed = sum(e.get("match_count") or 0 for e in events)
            embedded = sum(len(e.get("match") or []) for e in events)
            print(
                f"  window {w_start}..{w_end} truncated "
                f"({embedded}/{claimed} embedded) -> bisecting"
            )
        for h_start, h_end in halves:
            await self._fetch_window_complete(h_start, h_end, depth + 1)

    def _absorb(self, part: dict[str, Any]) -> None:
        """Store events, preferring entries that carry embedded match lists."""
        for ev in part.get("event", []) or []:
            eid = ev.get("event_id")
            if eid is None:
                continue
            existing = self._events.get(eid)
            new_has_matches = bool(ev.get("match"))
            old_has_matches = bool(existing and existing.get("match"))
            if existing is None or (new_has_matches and not old_has_matches):
                self._events[eid] = ev

    async def fetch(self, start: str, end: str) -> list[dict[str, Any]]:
        """Fetch complete TTR history events for [start, end] (ISO dates)."""
        s, e = _parse_iso(start), _parse_iso(end)
        if s > e:
            raise ValueError(f"start {start} after end {end}")

        for w_start, w_end in even_windows(s, e, self.window_days):
            await self._fetch_window_complete(w_start, w_end)

        events = sorted(
            self._events.values(),
            key=lambda ev: ev.get("event_date_time") or "",
            reverse=True,
        )
        if self.verbose:
            claimed = sum(ev.get("match_count") or 0 for ev in events)
            embedded = sum(len(ev.get("match") or []) for ev in events)
            print(
                f"✓ {len(events)} unique events | {embedded}/{claimed} matches "
                f"with full detail ({100 * embedded / claimed:.0f}%)" if claimed else
                f"✓ {len(events)} unique events | no matches recorded"
            )
        return events


async def fetch_history_range(
    start: str,
    end: str,
    client: MyTTHttpClient | None = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    verbose: bool = True,
) -> list[dict[str, Any]]:
    """Fetch complete TTR history events (incl. all match details) for a range.

    Args:
        start/end: ISO dates ``YYYY-MM-DD``, inclusive.
        client: optional shared MyTTHttpClient.
        window_days: initial walk step; truncated windows are bisected
            automatically down to single days.
        verbose: progress output.

    Returns:
        Deduplicated event dicts, newest first, with complete per-game
        detail wherever mytt records it.
    """
    return await HistoryFetcher(client, window_days=window_days, verbose=verbose).fetch(
        start, end
    )


def fetch_history_range_sync(start: str, end: str, **kwargs: Any) -> list[dict[str, Any]]:
    """Sync wrapper around :func:`fetch_history_range`."""
    return asyncio.run(fetch_history_range(start, end, **kwargs))
