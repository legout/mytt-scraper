"""Tests for aggregations over history events."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.aggregations import (
    home_away_split,
    opponent_stats,
    season_ttr_deltas,
    sparkline,
    ttr_summary_from_events,
)


def _ev(date: str, ttr: int, delta: int = 0, home=None, matches=None) -> dict:
    return {
        "event_date_time": f"{date} 18:00:00",
        "formattedEventDate": date,
        "ttr_after": ttr,
        "ttr_delta": delta,
        "home_team": home,
        "match_count": len(matches or []),
        "match": matches or [],
    }


def test_opponent_stats():
    events = [
        _ev("2020-01-01", 1600, matches=[
            {"other_person_name": "A", "own_sets": 3, "other_sets": 1},
            {"other_person_name": "A", "own_sets": 0, "other_sets": 3},
            {"other_person_name": "B", "own_sets": 3, "other_sets": 2},
        ]),
    ]
    rows = opponent_stats(events)
    assert len(rows) == 2
    a = next(r for r in rows if r["opponent"] == "A")
    assert a["matches"] == 2 and a["wins"] == 1 and a["losses"] == 1
    assert a["win_pct"] == 50
    b = next(r for r in rows if r["opponent"] == "B")
    assert b["matches"] == 1 and b["win_pct"] == 100


def test_home_away_split():
    events = [_ev("2020-01-01", 1600, home=True), _ev("2020-02-01", 1610, home=False), _ev("2020-03-01", 1620)]
    s = home_away_split(events)
    assert s["home"] == 1 and s["away"] == 1 and s["unknown"] == 1


def test_ttr_summary_from_events():
    events = [
        _ev("2020-01-01", 1600, delta=+10),
        _ev("2020-02-01", 1590, delta=-20),
        _ev("2020-03-01", 1615, delta=+25),
    ]
    s = ttr_summary_from_events(events)
    assert s["current"] == 1615
    assert s["start"] == 1600
    assert s["min"] == 1590 and s["max"] == 1615
    assert s["net_delta"] == 15
    assert s["ups"] == 2 and s["downs"] == 1


def test_season_ttr_deltas():
    events = [
        _ev("2019-06-01", 1580, delta=-10),
        _ev("2019-09-01", 1590, delta=+10),
        _ev("2020-01-01", 1600, delta=+10),
    ]
    deltas = season_ttr_deltas(events)
    assert deltas == [("2019", 0), ("2020", 10)]


def test_sparkline():
    s = sparkline([100, 200, 300])
    assert len(s) == 3
    # ascending values -> non-decreasing block heights
    blocks = "▁▂▃▄▅▆▇█"
    idx = [blocks.index(ch) for ch in s]
    assert idx == sorted(idx)
    assert sparkline([]) == ""


def test_against_real_cached_history():
    """Sanity-check against the real cached walk (if present)."""
    p = Path("/tmp/full_history.json")
    if not p.exists():
        return
    events = json.loads(p.read_text())
    rows = opponent_stats(events)
    assert rows, "no opponents aggregated from real data"
    top = rows[0]
    assert top["matches"] >= 5
    s = ttr_summary_from_events(events)
    assert s["current"] == 1636  # newest event ttr_after


if __name__ == "__main__":
    test_opponent_stats()
    test_home_away_split()
    test_ttr_summary_from_events()
    test_season_ttr_deltas()
    test_sparkline()
    print("aggregation tests passed")
