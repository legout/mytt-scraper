"""Tests for session_store (login/session persistence)."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.session_store import (
    clear_storage_state,
    has_session,
    is_fresh,
    load_storage_state,
    save_storage_state,
    to_cookie_jar,
)


def _state(ts: float | None = None) -> dict:
    s = {"cookies": [{"name": "kirby_session", "value": "abc", "domain": ".mytischtennis.de"}]}
    if ts is not None:
        s["mytt_saved_at"] = ts
    return s


def test_save_and_load_roundtrip(tmp_path):
    p = tmp_path / "sub" / "state.json"
    save_storage_state(_state(), p)
    assert load_storage_state(p) == _state()
    # restrictive permissions on token-bearing file
    assert (p.stat().st_mode & 0o777) == 0o600


def test_load_missing_or_corrupt_returns_none(tmp_path):
    assert load_storage_state(tmp_path / "nope.json") is None
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert load_storage_state(bad) is None


def test_clear_storage_state(tmp_path):
    p = tmp_path / "state.json"
    save_storage_state(_state(), p)
    assert clear_storage_state(p) is True
    assert clear_storage_state(p) is False  # already gone


def test_has_session():
    assert has_session(_state()) is True
    assert has_session({"cookies": []}) is False
    assert has_session(None) is False


def test_is_fresh_respects_age():
    now = time.time()
    assert is_fresh(_state(ts=now - 60), max_age=3600) is True
    assert is_fresh(_state(ts=now - 7200), max_age=3600) is False
    assert is_fresh({"cookies": [{"name": "x", "value": "y"}]}) is False  # no timestamp
    assert is_fresh(None) is False


def test_to_cookie_jar():
    jar = to_cookie_jar(
        {
            "cookies": [
                {"name": "a", "value": "1"},
                {"name": "b", "value": "2"},
            ]
        }
    )
    assert jar == {"a": "1", "b": "2"}
    assert to_cookie_jar(None) == {}


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        test_save_and_load_roundtrip(tmp)
        test_load_missing_or_corrupt_returns_none(tmp)
        test_clear_storage_state(tmp)
        test_has_session()
        test_is_fresh_respects_age()
        test_to_cookie_jar()
    print("All session_store tests passed!")
