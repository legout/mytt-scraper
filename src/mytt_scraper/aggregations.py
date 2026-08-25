"""Aggregation helpers over fetched TTR-history events.

Pure functions operating on the event dicts returned by
:mod:`mytt_scraper.history` — no I/O, fully unit-testable.
"""

from collections.abc import Iterator
from typing import Any


def _matches(events: list[dict[str, Any]]) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """Yield (event, match) pairs for all embedded matches."""
    for ev in events:
        for m in ev.get("match") or []:
            yield ev, m


def opponent_stats(
    events: list[dict[str, Any]], top: int = 15
) -> list[dict[str, Any]]:
    """Aggregate per-opponent: matches, wins, losses, win rate.

    Sorted by match count desc. Only opponents with >=1 match.
    """
    games: dict[str, list[bool]] = {}
    for _ev, m in _matches(events):
        name = m.get("other_person_name")
        if not name:
            continue
        won = (m.get("own_sets") or 0) > (m.get("other_sets") or 0)
        games.setdefault(name, []).append(won)

    rows = [
        {
            "opponent": name,
            "matches": len(results),
            "wins": sum(results),
            "losses": len(results) - sum(results),
            "win_pct": round(100 * sum(results) / len(results)),
        }
        for name, results in games.items()
    ]
    rows.sort(key=lambda r: (-r["matches"], -r["win_pct"]))
    return rows[:top]


def home_away_split(events: list[dict[str, Any]]) -> dict[str, int | None]:
    """Count home vs away team events (None if unknown)."""
    home = away = unknown = 0
    for ev in events:
        h = ev.get("home_team")
        if h is True:
            home += 1
        elif h is False:
            away += 1
        else:
            unknown += 1
    return {"home": home, "away": away, "unknown": unknown}


def ttr_summary_from_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    """TTR trajectory stats from the event list (no API call needed).

    The blob is stored oldest-first; we compute on date order regardless.
    """
    dated = sorted(
        (e for e in events if e.get("event_date_time") and e.get("ttr_after") is not None),
        key=lambda e: e["event_date_time"],
    )
    if not dated:
        return {"current": None, "min": None, "max": None, "net_delta": None}
    ttrs = [e["ttr_after"] for e in dated]
    first, last = ttrs[0], ttrs[-1]
    ups = sum(1 for e in dated if (e.get("ttr_delta") or 0) > 0)
    downs = sum(1 for e in dated if (e.get("ttr_delta") or 0) < 0)
    return {
        "current": last,
        "start": first,
        "min": min(ttrs),
        "max": max(ttrs),
        "net_delta": last - first,
        "events": len(dated),
        "ups": ups,
        "downs": downs,
    }


def sparkline(values: list[int], width: int = 60) -> str:
    """Render a unicode block-character sparkline of integer values."""
    blocks = "▁▂▃▄▅▆▇█"
    if not values:
        return ""
    step = max(1, len(values) // width)
    sampled = values[::step][:width]
    lo, hi = min(sampled), max(sampled)
    rng = hi - lo or 1
    return "".join(blocks[min(7, int((v - lo) * 8 / rng))] for v in sampled)


def season_ttr_deltas(events: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """Net TTR change per calendar year, oldest -> newest."""
    per_year: dict[str, int] = {}
    for ev in sorted(
        (e for e in events if e.get("event_date_time")),
        key=lambda e: e["event_date_time"],
    ):
        year = ev["event_date_time"][:4]
        per_year[year] = per_year.get(year, 0) + (ev.get("ttr_delta") or 0)
    return sorted(per_year.items())
