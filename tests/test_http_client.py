"""Tests for the throttled HTTP client (no live network)."""

import asyncio
import json
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import pytest

from mytt_scraper.http_client import CaptchaBlocked, MyTTHttpClient


def _resp(status=200, text="", content_type="text/html"):
    r = MagicMock()
    r.status_code = status
    r.text = text
    r.headers = {"content-type": content_type}
    return r


@pytest.fixture
def client(tmp_path):
    state = {
        "cookies": [{"name": "kirby_session", "value": "tok123", "domain": ".mytischtennis.de"}],
        "mytt_saved_at": 0,
    }
    p = tmp_path / "state.json"
    p.write_text(json.dumps(state))
    return MyTTHttpClient(storage_state_path=p, delay_min=0, delay_max=0)


def test_init_loads_cookies_from_state(client):
    assert client.has_cookies is True
    assert client._cookies["kirby_session"] == "tok123"


def test_throttle_enforces_delay():
    c = MyTTHttpClient.__new__(MyTTHttpClient)  # skip __init__ (no fastreq needed)
    c.delay_min = 0.05
    c.delay_max = 0.1
    c._last_request_at = None

    with patch("mytt_scraper.http_client.asyncio.sleep") as sleep:
        asyncio.run(c._throttle())
        assert sleep.called is False  # first request: no wait

        c._last_request_at = time.monotonic()  # just requested -> must wait
        asyncio.run(c._throttle())
        assert sleep.called is True


def test_captcha_detection_variants():
    assert MyTTHttpClient.looks_like_captcha(403, "") is True
    assert (
        MyTTHttpClient.looks_like_captcha(400, '{"error":"Captcha-Bestätigung ist erforderlich"}')
        is True
    )
    assert MyTTHttpClient.looks_like_captcha(200, "<div class='private-captcha'>") is True
    assert MyTTHttpClient.looks_like_captcha(200, "<html>normale Seite</html>") is False
    assert MyTTHttpClient.looks_like_captcha(500, "server error") is False


def test_get_raises_on_captcha_not_hammer(client):
    fake = _resp(400, '{"error":"Captcha-Bestätigung ist erforderlich"}')
    with patch.object(client._client, "request", new=AsyncMock(return_value=fake)), \
         pytest.raises(CaptchaBlocked):
        asyncio.run(client.get("https://www.mytischtennis.de/community", "probe"))


def test_get_returns_response(client):
    ok = _resp(200, '{"a":1}')
    with patch.object(client._client, "request", new=AsyncMock(return_value=ok)) as m:
        resp = asyncio.run(client.get("https://www.mytischtennis.de/x", "desc"))
        assert resp is ok
        assert m.call_args[0][0] == "https://www.mytischtennis.de/x"


def test_get_returns_none_on_transport_error(client):
    with patch.object(client._client, "request", new=AsyncMock(side_effect=RuntimeError("boom"))):
        assert asyncio.run(client.get("https://www.mytischtennis.de/x")) is None


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        state = {"cookies": [{"name": "k", "value": "v"}]}
        p = tmp / "s.json"
        p.write_text(json.dumps(state))
        c = MyTTHttpClient(storage_state_path=p, delay_min=0, delay_max=0)
    test_throttle_enforces_delay()
    test_captcha_detection_variants()
    print("All http_client tests passed!")
