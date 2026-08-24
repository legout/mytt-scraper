"""Session persistence for mytt_scraper.

Persists a Playwright storage-state (cookies + origins) to disk so that
logins are rare: the saved session is reused until it expires, and only
then is a fresh browser login performed.
"""

import json
import time
from pathlib import Path
from typing import Any

# Cookie names that indicate an authenticated mytischtennis.de session.
AUTH_COOKIE_HINTS = ("session", "auth", "token", "xsrf", "kirby")

DEFAULT_SESSION_PATH = Path(".mytt-session") / "storage-state.json"


def load_storage_state(path: Path = DEFAULT_SESSION_PATH) -> dict[str, Any] | None:
    """Load a persisted storage state, or None if missing/corrupt."""
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def save_storage_state(state: dict[str, Any], path: Path = DEFAULT_SESSION_PATH) -> None:
    """Persist a storage state with restrictive permissions (contains session tokens)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state))
    path.chmod(0o600)


def clear_storage_state(path: Path = DEFAULT_SESSION_PATH) -> bool:
    """Delete the persisted session. Returns True if a file was removed."""
    try:
        path.unlink()
        return True
    except OSError:
        return False


def has_session(state: dict[str, Any] | None) -> bool:
    """True if the state exists and contains at least one cookie."""
    if not state:
        return False
    cookies = state.get("cookies") or []
    return len(cookies) > 0


def session_age_seconds(state: dict[str, Any] | None, now: float | None = None) -> float | None:
    """Age of the saved session in seconds, or None if no timestamp recorded."""
    if not state:
        return None
    ts = state.get("mytt_saved_at")
    if ts is None:
        return None
    current = time.time() if now is None else now
    return max(0.0, current - float(ts))


MAX_SESSION_AGE_SECONDS = 14 * 24 * 3600  # re-login after two weeks regardless


def is_fresh(state: dict[str, Any] | None, max_age: float = MAX_SESSION_AGE_SECONDS) -> bool:
    """True if the session exists and is younger than max_age."""
    age = session_age_seconds(state)
    return state is not None and has_session(state) and age is not None and age <= max_age


def to_cookie_jar(state: dict[str, Any] | None) -> dict[str, str]:
    """Flatten a storage state into a simple name->value cookie dict."""
    if not state:
        return {}
    return {c["name"]: c["value"] for c in state.get("cookies", [])}
