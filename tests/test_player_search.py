"""Tests for the player search against the live API shape (no network).

Verified live 2026-12-05: items carry internal_id (NU id) but no
external_id; the server ignores pagesize and returns all hits with a
top-level total_count.
"""

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.player_search import PlayerSearcher

# Real response shape from POST /api/search/players (2026-12-05)
SEARCH_RESPONSE = {
    "results": [
        {
            "lastname": "Chen",
            "firstname": "Qiu-Zi",
            "person_id": 2337875,
            "internal_id": "NU2111178",
            "licence_club": "Taiwan (TPE-ITTF)",
            "dttb_player_id": None,
            "club_name": "Taiwan (TPE-ITTF)",
        },
        {
            "lastname": "Hedayatian",
            "firstname": "Qiumars",
            "person_id": 714585,
            "internal_id": "NU423891",
            "licence_club": "TSG Kaiserslautern (106)",
            "dttb_player_id": None,
            "club_name": "TSG Kaiserslautern",
        },
    ],
    "total_count": 2,
    "pages_count": 1,
    "page": 1,
    "pagesize": 2,
}


def _searcher() -> PlayerSearcher:
    return PlayerSearcher.__new__(PlayerSearcher)  # parse/search need no __init__ state


def test_parse_uses_internal_id_as_user_id():
    player = _searcher()._parse_search_api_player(SEARCH_RESPONSE["results"][0])
    assert player is not None
    assert player["user_id"] == "NU2111178"  # NU id, not the gone external_id
    assert player["internal_id"] == "NU2111178"
    assert player["personId"] == "2337875"
    assert player["club"] == "Taiwan (TPE-ITTF)"


def test_parse_drops_items_without_internal_id():
    assert (
        _searcher()._parse_search_api_player({"lastname": "X", "person_id": 1}) is None
    )
    assert _searcher()._parse_search_api_player("not a dict") is None  # type: ignore[arg-type]


def test_asearch_stops_when_all_hits_collected():
    """Server ignores pagesize and returns everything: no second page walk."""
    s = _searcher()
    client = MagicMock()
    fake = MagicMock(status_code=200)
    fake.json_data = SEARCH_RESPONSE
    client.request = AsyncMock(return_value=fake)
    s.http_client = lambda: client  # type: ignore[method-assign]

    players = asyncio.run(s.asearch_players("Qiu", pagesize=2, max_pages=3))
    assert len(players) == 2
    assert client.request.await_count == 1  # total_count reached after page 1
