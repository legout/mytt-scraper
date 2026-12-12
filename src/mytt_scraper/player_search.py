"""Player search for mytt_scraper.

Searches via ``POST /api/search/players`` through the throttled,
impersonated HTTP client. The interactive input() modes moved to
``scripts/`` — this module is library-only now.

Live response shape (verified 2026-12-05): items carry ``lastname,
firstname, person_id, internal_id, licence_club, dttb_player_id,
club_name`` plus top-level ``total_count / pages_count / page / pagesize``.
The server IGNORES ``pagesize`` (a single page already returns every hit),
so pagination stops on ``total_count`` instead of a per-page count.

``internal_id`` is the NU person id (e.g. ``NU1031817``) — the id space
:mod:`mytt_scraper.head_to_head` needs. The old ``external_id`` is no
longer returned by the API.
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
        """Search players by name via the mytt search API (blocking).

        Cannot be called from a running event loop — use
        :meth:`asearch_players` there.

        Args:
            query: Search term (player name, >= 3 characters).
            pagesize: Requested page size (server currently ignores it).
            max_pages: Upper bound on pages to walk.

        Returns:
            List of player dicts; ``user_id`` is the NU id (``internal_id``).
        """
        print(f"\nSearching for players: '{query}'")
        import asyncio

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError(
                "search_players() cannot be called from a running event "
                "loop; use asearch_players() instead"
            )
        return asyncio.run(
            self.asearch_players(query, pagesize=pagesize, max_pages=max_pages)
        )

    async def asearch_players(
        self,
        query: str,
        pagesize: int = 20,
        max_pages: int = 1,
    ) -> list[dict[str, Any]]:
        """Async variant of :meth:`search_players` for TUI workers."""
        from .http_client import CaptchaBlocked, RateLimited, SessionExpired

        search_url = SEARCH_PLAYERS_ENDPOINT
        client = self.http_client()

        players: list[dict[str, Any]] = []
        try:
            for page in range(1, max_pages + 1):
                data = {"query": query, "page": str(page), "pagesize": str(pagesize)}
                response = await client.request(
                    search_url,
                    method="POST",
                    data=data,
                    description=f"player search '{query}' page {page}",
                )
                if response is None or response.status_code != 200:
                    if page == 1:
                        status = response.status_code if response else "error"
                        print(f"  Search failed ({status})")
                    break
                result = response.json_data or {}
                items = result.get("results") or []
                for item in items:
                    player = self._parse_search_api_player(item)
                    if player:
                        players.append(player)
                # The server ignores pagesize and returns all hits at once;
                # once we hold total_count hits there is nothing left to walk.
                total = result.get("total_count")
                if not items or (total is not None and len(players) >= total):
                    break

            print(f"✓ Found {len(players)} player(s) via search API")
        except (CaptchaBlocked, RateLimited, SessionExpired):
            raise
        except Exception as e:
            print(f"  Search error: {e}")
        return players

    def _parse_search_api_player(self, item: dict[str, Any]) -> dict[str, Any] | None:
        """Parse a player item from the search API response."""
        if not isinstance(item, dict):
            return None

        internal_id = item.get("internal_id")  # NU id — best available key
        if not internal_id:
            return None

        return {
            "user_id": internal_id,  # NU id; used as the profile/H2H key
            "personId": str(item.get("person_id", "")),
            "internal_id": internal_id,
            "name": f"{item.get('firstname', '')} {item.get('lastname', '')}".strip(),
            "firstname": item.get("firstname"),
            "lastname": item.get("lastname"),
            "club": item.get("club_name") or item.get("licence_club"),
            "clubNr": None,
            "ttr": None,  # search API doesn't return TTR
            "source": "search_api",
        }

    def save_search_results_csv(
        self, results: list[dict[str, Any]], query: str
    ) -> None:
        """Save search results to CSV in the tables dir."""
        filename = f"search_{query.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        filepath = self.tables_dir / filename

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f, fieldnames=SEARCH_RESULTS_FIELDS, extrasaction="ignore"
            )
            writer.writeheader()
            writer.writerows(results)

        print(f"\n✓ Saved results to {filepath}")
