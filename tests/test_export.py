"""Tests for the mytt-web export mapping (no network)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.export import map_events, pb_id, season_of
from mytt_scraper.history import parse_history_blob
from mytt_scraper.utils import parse_multipart_json

FIXTURE = Path(__file__).parent / "fixtures" / "community_response.json"

EVENT = {
    "event_id": 4711,
    "event_date_time": "2025-11-30 18:00:00",
    "event_name": "Kreisliga A",
    "type": "meeting",
    "ttr_before": 1621,
    "ttr_after": 1627,
    "expected_result": "1,2345",
    "alteration_constant": 16,
    "match_count": 2,
    "match": [
        {
            "other_person_id": "NU1",
            "other_person_name": "Muster, Max",
            "other_team_name": "TTC X",
            "other_ttr": 1598,
            "scheduled": "2025-11-30 18:00:00",
            "type": "meeting",
            "expected_result": "0,6234",
            "own_sets": 3,
            "other_sets": 1,
            "own_set1": 11,
            "other_set1": 7,
            "own_set2": 9,
            "other_set2": 11,
            "own_set3": 11,
            "other_set3": 5,
            "own_set4": 11,
            "other_set4": 9,
            "own_set5": 0,
            "other_set5": 0,
            "own_set6": None,
            "other_set6": None,
        },
        {
            "other_person_id": "NU2",
            "other_person_name": "Probe, Paul",
            "other_team_name": None,
            "other_ttr": 1700,
            "scheduled": None,
            "type": "meeting",
            "expected_result": "0,3",
            "own_sets": 2,
            "other_sets": 3,
        },
    ],
}


def test_season_boundary_is_july():
    assert season_of("2025-07-01 10:00:00") == "25/26"
    assert season_of("2025-06-30 10:00:00") == "24/25"
    assert season_of("2000-01-05 10:00:00") == "99/00"


def test_pb_id_is_stable_and_valid():
    a = pb_id("match:4711:NU1:2025-11-30 18:00:00")
    assert a == pb_id("match:4711:NU1:2025-11-30 18:00:00")
    assert len(a) == 15 and a.isalnum() and a.islower()


def test_map_event_and_matches():
    (ev,), (m1, m2) = map_events([EVENT])
    assert ev["event_id"] == "4711" and ev["expected_result"] == 1.2345
    assert ev["date"] == "2025-11-30 18:00:00.000Z"
    assert m1["games"] == [[11, 7], [9, 11], [11, 5], [11, 9]]
    assert m1["won"] is True and m1["expected"] == 0.6234 and m1["season"] == "25/26"
    assert m1["own_ttr"] == 1621
    assert m2["won"] is False and m2["games"] == []
    assert m2["date"] == ev["date"]  # missing scheduled falls back to the event date
    assert m1["id"] != m2["id"]


def test_same_opponent_twice_in_one_event_gets_two_keys():
    """Seen live: tournament group + KO match vs the same player, same start time."""
    twice = dict(
        EVENT,
        match=[EVENT["match"][0], dict(EVENT["match"][0], own_sets=2, other_sets=3)],
    )
    _, (a, b) = map_events([twice])
    assert a["key"] != b["key"] and a["id"] != b["id"]
    assert b["key"] == a["key"] + "#1"


def test_real_payload_maps_without_duplicates():
    data, rem = parse_multipart_json(FIXTURE.read_text())
    events = parse_history_blob(data, rem)["event"]
    ev_rows, m_rows = map_events(events)
    assert len(ev_rows) == len(events)
    assert len(m_rows) == sum(len(e.get("match") or []) for e in events) > 0
    assert len({m["key"] for m in m_rows}) == len(m_rows)
    assert all(0 < m["expected"] < 1 for m in m_rows)
    assert all(m["sets_own"] + m["sets_other"] == len(m["games"]) for m in m_rows)
