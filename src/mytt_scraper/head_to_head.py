"""Head-to-head queries against mytischtennis.de's own /api/head-to-head.

Discovered 2026-08: the external-profile UI calls
``POST /api/head-to-head`` (form-encoded ``other_user=<NU-person-id>``)
with the session's own player as the reference. The response contains
every recorded match between the two players, with per-game scores.

ID spaces on mytt (careful — two different ones):
- search API returns ``person_id`` (e.g. 1287496) — NOT valid for H2H
- profiles / H2H use the ``NU`` person id (e.g. NU1031817); it appears as
  ``person_id`` in the external-profile payload metadata
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .config import BASE_URL, HEAD_TO_HEAD_ENDPOINT, SEARCH_PLAYERS_ENDPOINT
from .http_client import MyTTHttpClient


@dataclass(frozen=True)
class Game:
    """A single game within a match."""

    own: int
    other: int


@dataclass(frozen=True)
class HeadToHeadMatch:
    """One recorded match between the session player and the opponent."""

    date: datetime
    kind: str  # "meeting" | "tournament" | ...
    own_sets: int
    other_sets: int
    games: list[Game] = field(default_factory=list)

    @property
    def won(self) -> bool:
        return self.own_sets > self.other_sets

    @property
    def result(self) -> str:
        return f"{self.own_sets}:{self.other_sets}"


@dataclass(frozen=True)
class HeadToHead:
    """Full head-to-head between two players."""

    other_user: str  # NU person id of the opponent
    matches: list[HeadToHeadMatch] = field(default_factory=list)

    @property
    def wins(self) -> int:
        return sum(1 for m in self.matches if m.won)

    @property
    def losses(self) -> int:
        return sum(1 for m in self.matches if not m.won)

    @property
    def balance(self) -> str:
        return f"{self.wins}:{self.losses}"


def parse_head_to_head(payload: dict[str, Any]) -> HeadToHead:
    """Parse the JSON response of /api/head-to-head into typed objects."""
    matches: list[HeadToHeadMatch] = []
    for raw in payload.get("data", []) or []:
        sp = raw.get("set_points", {}) or {}
        games = [
            Game(own=int(g.get("own", 0)), other=int(g.get("other", 0)))
            for g in raw.get("sets", []) or []
        ]
        matches.append(
            HeadToHeadMatch(
                date=datetime.strptime(
                    raw.get("formattedScheduled", "01.01.1970"), "%d.%m.%Y"
                ),
                kind=str(raw.get("type", "unknown")),
                own_sets=int(sp.get("own", 0)),
                other_sets=int(sp.get("other", 0)),
                games=games,
            )
        )
    matches.sort(key=lambda m: m.date)
    return HeadToHead(other_user=str(payload.get("other_user", "")), matches=matches)


async def fetch_head_to_head(
    other_user: str,
    client: MyTTHttpClient | None = None,
) -> HeadToHead:
    """Fetch the head-to-head vs ``other_user`` (NU person id, e.g. '1031817').

    Uses the stored session; the reference player is whoever the session
    belongs to.
    """
    import json

    from .http_client import shared_client

    client = client or shared_client()
    resp = await client.request(
        HEAD_TO_HEAD_ENDPOINT,
        method="POST",
        data={"other_user": other_user},
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": f"{BASE_URL}/community/external-profile",
        },
        description=f"head-to-head vs {other_user}",
    )
    if resp is None or resp.status_code != 200:
        status = resp.status_code if resp is not None else "error"
        raise RuntimeError(f"head-to-head API returned {status}")
    return parse_head_to_head(json.loads(resp.text))


async def resolve_person_id(
    name: str,
    client: MyTTHttpClient | None = None,
) -> list[tuple[str, str, str]]:
    """Search players by name; return (NU person_id, name, club) candidates.

    The search API returns the NU id directly as ``internal_id`` (verified
    live 2026-12) — no profile hops needed. The search API's own
    ``person_id`` is a DIFFERENT id space (useless for H2H).
    """
    from .http_client import shared_client

    client = client or shared_client()
    resp = await client.request(
        SEARCH_PLAYERS_ENDPOINT,
        method="POST",
        data={"query": name, "page": "1", "pagesize": "20"},
        description=f"resolve person id '{name}'",
    )
    if resp is None or resp.status_code != 200:
        status = resp.status_code if resp is not None else "error"
        raise RuntimeError(f"player search returned {status}")

    out: list[tuple[str, str, str]] = []
    for item in (resp.json_data or {}).get("results", []) or []:
        internal = str(item.get("internal_id") or "")
        if internal.startswith("NU"):
            out.append(
                (
                    internal[2:],
                    f"{item.get('lastname', '')}, {item.get('firstname', '')}",
                    item.get("club_name") or "",
                )
            )
    return out[:5]  # cap UI candidate list
