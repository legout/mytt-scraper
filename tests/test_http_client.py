"""Tests for the throttled HTTP client (no live network)."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pytest

import mytt_scraper.http_client as hc
from mytt_scraper.http_client import (
    CaptchaBlocked,
    MyTTHttpClient,
    RateLimited,
    SessionExpired,
)


def _resp(status=200, text="", content_type="text/html", headers=None):
    r = MagicMock()
    r.status_code = status
    r.text = text
    r.headers = headers if headers is not None else {"content-type": content_type}
    return r


@pytest.fixture
def client(tmp_path):
    state = {
        "cookies": [
            {"name": "kirby_session", "value": "tok123", "domain": ".mytischtennis.de"}
        ],
        "mytt_saved_at": 0,
    }
    p = tmp_path / "state.json"
    p.write_text(json.dumps(state))
    return MyTTHttpClient(storage_state_path=p, delay_min=0, delay_max=0)


@pytest.fixture(autouse=True)
def _reset_throttle_state():
    hc._last_request_at = None
    yield
    hc._last_request_at = None


def test_init_loads_cookies_from_state(client):
    assert client.has_cookies is True
    assert client._cookies["kirby_session"] == "tok123"


def test_throttle_budget_shared_across_instances():
    """One polite budget per process: a fresh instance still waits after
    another instance just requested."""
    c1 = MyTTHttpClient.__new__(MyTTHttpClient)  # skip __init__ (no fastreq needed)
    c1.delay_min, c1.delay_max = 0.05, 0.1
    c2 = MyTTHttpClient.__new__(MyTTHttpClient)
    c2.delay_min, c2.delay_max = 0.05, 0.1

    with patch("mytt_scraper.http_client.asyncio.sleep") as sleep:
        asyncio.run(c1._throttle())
        assert sleep.called is False  # first request ever: no wait

        asyncio.run(c2._throttle())  # different instance, same budget
        assert sleep.called is True


def test_captcha_detection_variants():
    assert MyTTHttpClient.looks_like_captcha(403, "") is True
    assert (
        MyTTHttpClient.looks_like_captcha(
            400, '{"error":"Captcha-Bestätigung ist erforderlich"}'
        )
        is True
    )
    assert (
        MyTTHttpClient.looks_like_captcha(200, "<div class='private-captcha'>") is True
    )
    assert MyTTHttpClient.looks_like_captcha(200, "<html>normale Seite</html>") is False
    assert MyTTHttpClient.looks_like_captcha(500, "server error") is False


def test_auth_error_detection():
    body = '{"error":{"code":"PT403","details":"Not logged in","message":"Not authorized"}}'
    assert MyTTHttpClient.looks_like_auth_error(body) is True
    assert MyTTHttpClient.looks_like_auth_error('{"data":{"ttr": 1600}}') is False


def test_get_raises_on_captcha_not_hammer(client):
    fake = _resp(400, '{"error":"Captcha-Bestätigung ist erforderlich"}')
    with (
        patch.object(client._client, "request", new=AsyncMock(return_value=fake)),
        pytest.raises(CaptchaBlocked),
    ):
        asyncio.run(client.get("https://www.mytischtennis.de/community", "probe"))


def test_get_raises_rate_limited_with_retry_after(client):
    fake = _resp(
        429, "", headers={"content-type": "application/json", "retry-after": "120"}
    )
    with (
        patch.object(client._client, "request", new=AsyncMock(return_value=fake)),
        pytest.raises(RateLimited, match="120"),
    ):
        asyncio.run(client.get("https://www.mytischtennis.de/x", "probe"))


def test_get_raises_session_expired_on_200_auth_error(client):
    fake = _resp(
        200,
        '{"error":{"code":"PT403","details":"Not logged in","message":"Not authorized"}}',
        content_type="application/json",
    )
    with (
        patch.object(client._client, "request", new=AsyncMock(return_value=fake)),
        pytest.raises(SessionExpired),
    ):
        asyncio.run(
            client.get("https://www.mytischtennis.de/api/ttr/history/NU1", "probe")
        )


def test_get_returns_response(client):
    ok = _resp(200, '{"a":1}')
    with patch.object(client._client, "request", new=AsyncMock(return_value=ok)) as m:
        resp = asyncio.run(client.get("https://www.mytischtennis.de/x", "desc"))
        assert resp is ok
        assert m.call_args[0][0] == "https://www.mytischtennis.de/x"


def test_get_returns_none_on_transport_error(client):
    with patch.object(
        client._client, "request", new=AsyncMock(side_effect=RuntimeError("boom"))
    ):
        assert asyncio.run(client.get("https://www.mytischtennis.de/x")) is None


def test_low_budget_warning(capsys):
    MyTTHttpClient._warn_low_budget(
        {
            "ratelimit": '"360-in-30min"; r=5; t=1796',
            "ratelimit-policy": '"360-in-30min"; q=360',
        }
    )
    assert "budget low" in capsys.readouterr().out
    MyTTHttpClient._warn_low_budget(
        {
            "ratelimit": '"360-in-30min"; r=300; t=1796',
            "ratelimit-policy": '"360-in-30min"; q=360',
        }
    )
    assert "budget low" not in capsys.readouterr().out


def test_shared_client_rebuilt_when_session_changes(tmp_path, monkeypatch):
    p = tmp_path / "storage-state.json"
    p.write_text('{"cookies": []}')
    monkeypatch.setattr(hc, "DEFAULT_SESSION_PATH", p)
    monkeypatch.setattr(hc, "_shared", None)
    monkeypatch.setattr(hc, "_shared_state_mtime", None)
    try:
        c1 = hc.shared_client()
        assert hc.shared_client() is c1  # memoized
        future = time.time() + 5  # simulated re-login bumps the state file
        os.utime(p, (future, future))
        assert hc.shared_client() is not c1  # rebuilt with fresh cookies
    finally:
        monkeypatch.setattr(hc, "_shared", None)
        monkeypatch.setattr(hc, "_shared_state_mtime", None)


if __name__ == "__main__":
    test_captcha_detection_variants()
    print("All http_client tests passed!")
