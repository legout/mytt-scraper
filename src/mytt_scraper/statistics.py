"""Account statistics from mytt's /api/statistics/self endpoints.

Verified live 2026-08-25:
    GET /api/statistics/self/ttr-summary ->
    {"data": {"maxTtr": 1712, "maxTtrDate": "30.11.2024",
              "qttrDate": "11.08.2026"}}
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .config import TTR_SUMMARY_ENDPOINT
from .http_client import MyTTHttpClient


@dataclass(frozen=True)
class TtrSummary:
    """Personal TTR summary for the session player."""

    max_ttr: int | None
    max_ttr_date: datetime | None
    qttr_date: datetime | None


def _parse_date(s: Any) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.strptime(str(s), "%d.%m.%Y")
    except ValueError:
        return None


def parse_ttr_summary(payload: dict[str, Any]) -> TtrSummary:
    """Parse the ttr-summary JSON into a typed object."""
    data = payload.get("data", {}) or {}
    return TtrSummary(
        max_ttr=int(data["maxTtr"]) if data.get("maxTtr") is not None else None,
        max_ttr_date=_parse_date(data.get("maxTtrDate")),
        qttr_date=_parse_date(data.get("qttrDate")),
    )


async def fetch_ttr_summary(client: MyTTHttpClient | None = None) -> TtrSummary:
    """Fetch the TTR summary for the session player (requires stored session)."""
    import json

    own_client = client is None
    if own_client:
        client = MyTTHttpClient()

    resp = await client.get(TTR_SUMMARY_ENDPOINT, "ttr summary")
    if resp is None or resp.status_code != 200:
        status = resp.status_code if resp is not None else "error"
        raise RuntimeError(f"ttr-summary returned {status}")
    return parse_ttr_summary(json.loads(resp.text))
