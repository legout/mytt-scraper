"""Tests for the head-to-head module (no live network)."""

import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


from mytt_scraper.head_to_head import Game, HeadToHeadMatch, parse_head_to_head

# Real payload shape from /api/head-to-head (Volker vs Jens, 2026-08-25)
REAL_PAYLOAD = {
    "data": [
        {
            "sets": [
                {"own": 12, "other": 10},
                {"own": 11, "other": 7},
                {"own": 7, "other": 11},
                {"own": 11, "other": 5},
            ],
            "type": "meeting",
            "points": {"own": 1, "other": 0},
            "scheduled": "2008-02-02 18:00:00",
            "set_points": {"own": 3, "other": 1},
            "formattedScheduled": "02.02.2008",
        },
        {
            "sets": [
                {"own": 5, "other": 11},
                {"own": 10, "other": 12},
                {"own": 4, "other": 11},
            ],
            "type": "tournament",
            "points": {"own": 0, "other": 1},
            "scheduled": "2015-06-01 20:30:00",
            "set_points": {"own": 0, "other": 3},
            "formattedScheduled": "01.06.2015",
        },
        {
            "sets": [
                {"own": 5, "other": 11},
                {"own": 11, "other": 9},
                {"own": 9, "other": 11},
                {"own": 7, "other": 11},
            ],
            "type": "tournament",
            "scheduled": "2016-08-19 20:30:00",
            "set_points": {"own": 1, "other": 3},
            "formattedScheduled": "19.08.2016",
        },
    ]
}


def test_parse_real_payload():
    h2h = parse_head_to_head(REAL_PAYLOAD)
    assert len(h2h.matches) == 3
    # sorted by date
    assert [m.date.year for m in h2h.matches] == [2008, 2015, 2016]
    first = h2h.matches[0]
    assert first.date == datetime(2008, 2, 2)
    assert first.kind == "meeting"
    assert first.result == "3:1"
    assert first.won is True
    assert len(first.games) == 4
    assert first.games[0] == Game(own=12, other=10)
    # balance 1 win : 2 losses
    assert h2h.wins == 1
    assert h2h.losses == 2
    assert h2h.balance == "1:2"


def test_parse_empty_and_malformed():
    assert parse_head_to_head({"data": []}).matches == []
    assert parse_head_to_head({}).matches == []
    # missing optional fields don't crash
    h2h = parse_head_to_head({"data": [{"formattedScheduled": "01.01.2020"}]})
    assert h2h.matches[0].own_sets == 0
    assert h2h.matches[0].won is False


def test_match_dataclass():
    m = HeadToHeadMatch(
        date=datetime(2020, 1, 1),
        kind="meeting",
        own_sets=3,
        other_sets=2,
        games=[Game(11, 9)],
    )
    assert m.won is True
    assert m.result == "3:2"


def test_fetch_uses_client_and_parses():
    import asyncio

    from mytt_scraper.head_to_head import fetch_head_to_head

    client = MagicMock()
    fake = MagicMock(status_code=200, text='{"data": []}')
    client.request = AsyncMock(return_value=fake)

    h2h = asyncio.run(fetch_head_to_head("1031817", client=client))
    assert h2h.matches == []
    # called with form-encoded other_user via the public request path
    call = client.request.call_args
    assert call.kwargs["data"] == {"other_user": "1031817"}
    assert call.kwargs["method"] == "POST"
    assert "Referer" in call.kwargs["headers"]


def test_resolve_person_id_uses_internal_id():
    import asyncio

    from mytt_scraper.head_to_head import resolve_person_id

    client = MagicMock()
    fake = MagicMock(status_code=200)
    fake.json_data = {
        "results": [
            {
                "lastname": "Qiu",
                "firstname": "Dang",
                "internal_id": "NU7535",
                "club_name": "Borussia Düsseldorf",
                "person_id": 344349,
            },
            {"lastname": "NoId", "firstname": "X", "internal_id": None},
        ]
    }
    client.request = AsyncMock(return_value=fake)

    out = asyncio.run(resolve_person_id("Qiu", client=client))
    # NU prefix stripped; items without internal_id are skipped
    assert out == [("7535", "Qiu, Dang", "Borussia Düsseldorf")]
