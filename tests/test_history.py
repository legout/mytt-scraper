"""Tests for the windowed history fetcher (no live network)."""

import json
import sys
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.history import (
    bisect_windows,
    even_windows,
    fetch_history_range,
    merge_histories,
    parse_history_blob,
    window_complete,
)


def test_even_windows():
    ws = even_windows(date(2008, 1, 1), date(2008, 12, 31), 92)
    assert ws[0] == (date(2008, 1, 1), date(2008, 4, 1))
    assert all((e - s).days < 92 for s, e in ws)
    # covers the full range contiguously, no gaps or overlaps
    assert ws[0][0] == date(2008, 1, 1)
    assert ws[-1][1] == date(2008, 12, 31)
    for (_, e1), (s2, _) in zip(ws, ws[1:]):
        assert s2 == e1 + timedelta(days=1)
    # single day range
    assert even_windows(date(2020, 6, 1), date(2020, 6, 1), 92) == [
        (date(2020, 6, 1), date(2020, 6, 1))
    ]


def test_bisect_windows():
    halves = bisect_windows(date(2008, 1, 1), date(2008, 12, 31))
    # mid = Jan 1 + 183 days (leap year) = Jul 1
    assert halves == [(date(2008, 1, 1), date(2008, 7, 1)), (date(2008, 7, 2), date(2008, 12, 31))]
    # contiguous: no day lost or doubled
    assert halves[0][0] < halves[0][1] < halves[1][0] <= halves[1][1]
    # single day cannot split
    assert bisect_windows(date(2020, 6, 1), date(2020, 6, 1)) == []


def test_window_complete():
    full = {"event": [{"event_id": 1, "match_count": 2, "match": [{}, {}]}]}
    partial = {"event": [{"event_id": 1, "match_count": 5, "match": [{}]}]}
    zero = {"event": [{"event_id": 1, "match_count": 0}]}  # legitimately no matches
    assert window_complete(full) is True
    assert window_complete(partial) is False
    assert window_complete(zero) is True


def test_parse_history_blob():
    hist = {"ttr": 1636, "event": [{"event_id": 1}]}
    blob = {"abc|data": hist}
    remaining = "\n\ndata:" + json.dumps(blob)
    out = parse_history_blob({}, remaining)
    assert out == hist
    assert parse_history_blob({}, None) == {}
    assert parse_history_blob({}, "no marker here") == {}
    assert parse_history_blob({}, "data:{broken") == {}


def test_merge_histories_dedup_prefers_match_detail():
    a = {"event": [{"event_id": 2}, {"event_id": 1}]}
    b = {"event": [{"event_id": 3}, {"event_id": 1}]}
    merged = merge_histories([a, b])
    ids = [e["event_id"] for e in merged]
    assert ids == [2, 1, 3]


def test_fetch_bisects_on_truncation():
    """A truncated window must be re-fetched in halves; final result complete."""
    import asyncio

    # Script: initial Q1 window returns 1 event claiming 3 matches but only
    # 1 embedded -> truncated. Halves: H1 returns the event COMPLETE,
    # H2 returns an unrelated event.
    responses = [
        # Q1 (Jan-Mar): truncated
        [{"event_id": 1, "match_count": 3, "match": [{"g": 1}]}],
        # Q2 (Apr-Jun): fine
        [{"event_id": 2, "match_count": 1, "match": [{"g": 2}]}],
        # Q1-H1 (Jan-Feb): complete version of event 1
        [{"event_id": 1, "match_count": 3, "match": [{"g": 1}, {"g": 2}, {"g": 3}]}],
        # Q1-H2 (Mar): empty but complete
        [],
        # Q2-H1: complete
        [],
        # Q2-H2: complete
        [],
    ]
    client = _make_client_with_events(responses)
    events = asyncio.run(
        fetch_history_range("2008-01-01", "2008-06-30", client=client, verbose=False)
    )
    by_id = {e["event_id"]: e for e in events}
    assert set(by_id) == {1, 2}
    # window URLs are well-formed: one query string, real dates filled in
    first_url = client.request.call_args_list[0].args[0]
    assert first_url.count("?") == 1 and "{" not in first_url
    assert "from=2008-01-01" in first_url
    # event 1 came from the bisection re-fetch with ALL matches embedded
    assert len(by_id[1]["match"]) == 3


def _make_client_with_events(events_per_call):
    client = MagicMock()
    calls = {"n": 0}

    async def fake_request(url, **kwargs):
        evs = events_per_call[min(calls["n"], len(events_per_call) - 1)]
        calls["n"] += 1
        blob = json.dumps({"abc|data": {"ttr": 1600, "event": evs}})
        resp = MagicMock()
        resp.status_code = 200
        resp.text = f"main\n\ndata:{blob}\ndata:trailing"
        return resp

    client.request = AsyncMock(side_effect=fake_request)
    client._client.request = AsyncMock(side_effect=fake_request)
    return client


def test_fetch_rejects_inverted():
    import asyncio

    try:
        asyncio.run(fetch_history_range("2010-01-01", "2009-01-01", client=MagicMock()))
        raised = False
    except ValueError:
        raised = True
    assert raised
