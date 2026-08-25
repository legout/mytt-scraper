"""MyTischtennis.de Scraper

A Python package for logging into mytischtennis.de and fetching player data
including TTR rankings, league tables, and match history.
"""

from .config import (
    API_HEADERS,
    BASE_URL,
    EXTERNAL_PROFILE_ENDPOINT,
    LOGIN_URL,
    OWN_PROFILE_ENDPOINT,
    TABLES_DIR_NAME,
)
from .head_to_head import (
    Game,
    HeadToHead,
    HeadToHeadMatch,
    fetch_head_to_head,
    parse_head_to_head,
    resolve_person_id,
)
from .history import fetch_history_range, merge_histories, parse_history_blob
from .player_search import PlayerSearcher
from .scraper import MyTischtennisScraper
from .statistics import TtrSummary, fetch_ttr_summary, parse_ttr_summary

# In-memory table extraction - available both as module-level function
# and as method on MyTischtennisScraper instance
from .utils import extract_flat_tables

__all__ = [
    "API_HEADERS",
    "BASE_URL",
    "EXTERNAL_PROFILE_ENDPOINT",
    "LOGIN_URL",
    "OWN_PROFILE_ENDPOINT",
    "TABLES_DIR_NAME",
    "Game",
    "HeadToHead",
    "HeadToHeadMatch",
    "MyTischtennisScraper",
    "PlayerSearcher",
    "TtrSummary",
    "extract_flat_tables",
    "fetch_head_to_head",
    "fetch_history_range",
    "fetch_ttr_summary",
    "merge_histories",
    "parse_head_to_head",
    "parse_history_blob",
    "parse_ttr_summary",
    "resolve_person_id",
]

__version__ = "0.1.0"
