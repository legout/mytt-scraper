"""Tests for the windowed history fetcher (no live network)."""

import json
import sys
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.history import (
    merge_histories,
    parse_history_blob,
    quarter_windows,
)


def test_quarter_windows_basic():
    ws = quarter_windows(date(2008, 1, 1), date(2008, 12, 31))
    assert len(ws) == 4
    assert ws[0] == (date(2008, 1, 1), date(2008, 3, 31))
    assert ws[1] == (date(2008, 4, 1), date(2008, 6, 30))
    assert ws[2] == (date(2008, 7, 1), date(2008, 9, 30))
    assert ws[3] == (date(2008, 10, 1), date(2008, 12, 31))


def test_quarter_windows_partial_and_span():
    # partial start quarter
    ws = quarter_windows(date(2008, 2, 15), date(2008, 5, 10))
    assert ws[0] == (date(2008, 2, 15), date(2008, 3, 31))
    assert ws[1] == (date(2008, 4, 1), date(2008, 5, 10))
    # multi-year span
    ws = quarter_windows(date(2007, 11, 1), date(2008, 2, 29))
    assert len(ws) == 2
    assert ws[0] == (date(2007, 11, 1), date(2007, 12, 31))
    assert ws[1] == (date(2008, 1, 1), date(2008, 2, 29))  # leap year
    # single day
    assert quarter_windows(date(2020, 6, 1), date(2020, 6, 1)) == [
        (date(2020, 6, 1), date(2020, 6, 1))
    ]


def test_parse_history_blob():
    hist = {"ttr": 1636, "event": [{"event_id": 1}]}
    blob = {"abc|data": hist}
    remaining = "\n\ndata:" + json.dumps(blob)
    out = parse_history_blob({}, remaining)
    assert out == hist
    # absent / malformed -> empty dict
    assert parse_history_blob({}, None) == {}
    assert parse_history_blob({}, "no marker here") == {}
    assert parse_history_blob({}, "data:{broken") == {}


def test_merge_histories_dedup_and_order():
    a = {"event": [{"event_id": 2}, {"event_id": 1}]}
    b = {"event": [{"event_id": 3}, {"event_id": 1}]}  # 1 overlaps window edge
    merged = merge_histories([a, b])
    ids = [e["event_id"] for e in merged]
    assert ids == [2, 1, 3]  # first-seen order preserved, dup dropped
    assert len(merged) == 3


def _make_client_with_events(events_per_call):
    """Client mock returning a fresh deferred blob per call."""
    client = MagicMock()
    calls = {"n": 0}

    async def fake_request(url, **kwargs):
        evs = events_per_call[calls["n"]]
        calls["n"] += 1
        blob = json.dumps({"abc|data": {"ttr": 1600, "event": evs}})
        resp = MagicMock()
        resp.status_code = 200
        resp.text = f"main\n\ndata:{blob}\ndata:trailing"
        return resp

    client._client.request = AsyncMock(side_effect=fake_request)
    client._client.__aenter__ = AsyncMock(return_value=client._client)
    client._client.__aexit__ = AsyncMock(return_value=False)
    client._throttle = AsyncMock()
    return client


def test_fetch_history_range_walks_windows():
    import asyncio

    from mytt_scraper.history import fetch_history_range

    jan = [{"event_id": 1, "match_count": 2, "match": [{}, {}]}]
    apr = [{"event_id": 2, "match_count": 1, "match": [{}]}]

    client = _make_client_with_events([jan, apr])
    # Jan..Apr spans two quarter windows -> two fetches
    events = asyncio.run(fetch_history_range("2008-01-01", "2008-04-30", client=client))
    assert [e["event_id"] for e in events] == [1, 2]
    assert client._client.request.call_count == 2


def test_fetch_history_range_rejects_inverted():
    import asyncio

    from mytt_scraper.history import fetch_history_range

    try:
        asyncio.run(fetch_history_range("2010-01-01", "2009-01-01", client=MagicMock()))
        raised = False
    except ValueError:
        raised = True
    assert raised


if __name__ == "__main__":

    test_quarter_windows_basic()
    test_quarter_windows_partial_and_span()
    test_parse_history_blob()
    test_merge_histories_dedup_and_order()
    test_fetch_history_range_walks_windows()
    test_fetch_history_range_rejects_inverted()
    print("All history tests passed!")
