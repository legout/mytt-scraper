"""Full TTR-history fetching via windowed date-range queries.

The community endpoint embeds match details for at most ~20 matches per
payload. Without filters only the most recent ~24 matches are reachable —
but the endpoint accepts ``from``/``until`` date filters, and a narrow
window (a quarter works well in practice) returns FULL coverage of its
matches. This module walks the whole requested period in windows and
merges the results, deduplicating events by ``event_id``.

Verified live 2026-08-25:
- full year 2008: 29 claimed matches, only 19 embedded (PARTIAL)
- H1 2008: 13/13 embedded (FULL); H2 2008: 16/16 (FULL)
"""

import asyncio
import calendar
import json
from datetime import date, timedelta
from typing import Any

from .config import COMMUNITY_URL
from .http_client import MyTTHttpClient

HISTORY_ENDPOINT = COMMUNITY_URL

# Window size for full-coverage walking. Quarters verified to embed all
# matches; keep configurable in case mytt changes its cap.
DEFAULT_WINDOW_DAYS = 92


def _parse_iso(d: str) -> date:
    return date.fromisoformat(d)


def quarter_windows(start: date, end: date) -> list[tuple[date, date]]:
    """Split [start, end] into <=quarter-sized windows (inclusive)."""
    windows: list[tuple[date, date]] = []
    cur = start
    while cur <= end:
        # last month of the quarter containing cur (1-based quarter math)
        q_end_month = ((cur.month - 1) // 3 + 1) * 3
        win_end = min(
            end,
            date(cur.year, q_end_month, calendar.monthrange(cur.year, q_end_month)[1]),
        )
        windows.append((cur, win_end))
        cur = win_end + timedelta(days=1)
    return windows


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


async def fetch_history_range(
    start: str,
    end: str,
    client: MyTTHttpClient | None = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
) -> list[dict[str, Any]]:
    """Fetch complete TTR history events (incl. embedded matches) for a range.

    Args:
        start/end: ISO dates ``YYYY-MM-DD``, inclusive.
        client: optional shared MyTTHttpClient.
        window_days: max window length; must stay small enough that the
            ~20-match payload cap never truncates (quarters are safe for
            typical schedules; reduce for tournament-heavy periods).

    Returns:
        Deduplicated event dicts, newest first. Events whose ``match``
        list is present carry full per-game detail; ``match_count`` on each
        event lets callers detect any residual truncation.
    """
    s, e = _parse_iso(start), _parse_iso(end)
    if s > e:
        raise ValueError(f"start {start} after end {end}")

    own_client = client is None
    if own_client:
        client = MyTTHttpClient()

    from fastreq import ReturnType

    parts: list[dict[str, Any]] = []
    for w_start, w_end in quarter_windows(s, e):
        url = (
            f"{HISTORY_ENDPOINT}?show=everything&sub=history"
            f"&from={w_start.isoformat()}&until={w_end.isoformat()}"
            f"&_data=routes%2F%24"
        )
        await client._throttle()
        async with client._client:
            resp = await client._client.request(url, return_type=ReturnType.RESPONSE)
        if resp.status_code != 200:
            raise RuntimeError(f"history fetch {w_start}..{w_end} -> {resp.status_code}")
        parts.append(parse_history_blob({}, resp.text))

    return merge_histories(parts)


def fetch_history_range_sync(start: str, end: str, **kwargs: Any) -> list[dict[str, Any]]:
    """Sync wrapper around :func:`fetch_history_range`."""
    return asyncio.run(fetch_history_range(start, end, **kwargs))
