"""Player search for mytt_scraper.

Searches via ``POST /api/search/players`` through the throttled,
impersonated HTTP client. The interactive input() modes moved to
``scripts/`` — this module is library-only now.

Note on ID spaces: the search API's ``person_id`` (e.g. 1287496) is NOT
the id used by /api/head-to-head (NU ids, e.g. NU1031817); use
:mod:`mytt_scraper.head_to_head.resolve_person_id` when an NU id is
needed.
"""

import csv
from datetime import datetime
from typing import Any

from .config import SEARCH_PLAYERS_ENDPOINT, SEARCH_RESULTS_FIELDS
from .scraper import MyTischtennisScraper


class PlayerSearcher(MyTischtennisScraper):
    """Extends MyTischtennisScraper with player search functionality."""

    def search_players(
        self,
        query: str,
        pagesize: int = 20,
        max_pages: int = 1,
    ) -> list[dict[str, Any]]:
        """Search players by name via the mytt search API.

        Args:
            query: Search term (player name).
            pagesize: Results per page (API max ~50).
            max_pages: How many pages to walk (common names truncate at 1).

        Returns:
            List of player dicts; ``user_id`` is the external-profile key.
        """
        print(f"\nSearching for players: '{query}'")
        return self._search_via_api(query, pagesize=pagesize, max_pages=max_pages)

    def _search_via_api(
        self,
        query: str,
        pagesize: int = 20,
        max_pages: int = 1,
    ) -> list[dict[str, Any]]:
        """POST query={q}&page={n}&pagesize={n} per page and merge results."""
        import asyncio

        search_url = SEARCH_PLAYERS_ENDPOINT
        client = self.http_client()

        players: list[dict[str, Any]] = []
        try:
            import asyncio

            in_loop = False
            try:
                asyncio.get_running_loop()
                in_loop = True
            except RuntimeError:
                pass
            if in_loop:
                raise RuntimeError(
                    "search_players() cannot be called from a running event "
                    "loop; use asearch_players() instead"
                )
            for page in range(1, max_pages + 1):
                data = {"query": query, "page": str(page), "pagesize": str(pagesize)}
                response = asyncio.run(
                    client.request(search_url, method="POST", data=data)
                )
                if response is None or response.status_code != 200:
                    if page == 1:
                        status = response.status_code if response else "error"
                        print(f"  Search failed ({status})")
                    break
                result = response.json_data or {}
                items = result.get("results") or []
                if not items:
                    break
                for item in items:
                    player = self._parse_search_api_player(item)
                    if player:
                        players.append(player)
                if len(items) < pagesize:
                    break  # last page

            print(f"✓ Found {len(players)} player(s) via search API")
        except Exception as e:
            print(f"  Search error: {e}")
        return players

    async def asearch_players(
        self,
        query: str,
        pagesize: int = 20,
        max_pages: int = 1,
    ) -> list[dict[str, Any]]:
        """Async variant of :meth:`search_players` for TUI workers."""
        search_url = SEARCH_PLAYERS_ENDPOINT
        client = self.http_client()

        players: list[dict[str, Any]] = []
        try:
            for page in range(1, max_pages + 1):
                data = {"query": query, "page": str(page), "pagesize": str(pagesize)}
                response = await client.request(search_url, method="POST", data=data)
                if response is None or response.status_code != 200:
                    if page == 1:
                        status = response.status_code if response else "error"
                        print(f"  Search failed ({status})")
                    break
                result = response.json_data or {}
                items = result.get("results") or []
                if not items:
                    break
                for item in items:
                    player = self._parse_search_api_player(item)
                    if player:
                        players.append(player)
                if len(items) < pagesize:
                    break  # last page

            print(f"✓ Found {len(players)} player(s) via search API")
        except Exception as e:
            print(f"  Search error: {e}")
        return players

    def _parse_search_api_player(self, item: dict[str, Any]) -> dict[str, Any] | None:
        """Parse a player item from the search API response."""
        if not isinstance(item, dict):
            return None

        player = {
            "user_id": item.get("external_id"),  # key for fetching profiles
            "personId": str(item.get("person_id", "")),
            "external_id": item.get("external_id"),
            "internal_id": item.get("internal_id"),
            "name": f"{item.get('firstname', '')} {item.get('lastname', '')}".strip(),
            "firstname": item.get("firstname"),
            "lastname": item.get("lastname"),
            "club": item.get("club_name") or item.get("licence_club"),
            "clubNr": None,
            "ttr": None,  # search API doesn't return TTR
            "source": "search_api",
        }

        return player if player["user_id"] else None

    def save_search_results_csv(self, results: list[dict[str, Any]], query: str) -> None:
        """Save search results to CSV in the tables dir."""
        filename = f"search_{query.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        filepath = self.tables_dir / filename

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=SEARCH_RESULTS_FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(results)

        print(f"\n✓ Saved results to {filepath}")
