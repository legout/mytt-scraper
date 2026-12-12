"""Throttled HTTP client for mytt_scraper.

Uses `fastreq <https://github.com/legout/fastreq>`_ with the curl_cffi
backend (browser TLS/JA3 impersonation) so bulk scraping traffic looks like
a real Chrome client — matching the fingerprint of the Playwright login.

Features:
- cookie jar loaded from the persisted storage state (session continuity),
- one polite budget per process: ~1 request / 3–5 s with jitter, shared by
  every client instance (module-level throttle state),
- server-advertised budget honoured: the remaining ``ratelimit`` count is
  reported when it runs low, and a 429 raises :class:`RateLimited` with the
  advertised ``Retry-After``,
- captcha / block detection: stops instead of hammering,
- auth errors in a 200 body (mytt's /api endpoints answer ``PT403`` with
  HTTP 200) raise :class:`SessionExpired` instead of parsing garbage,
- fixed browser identity: no UA churn, impersonation supplies headers.

Data on mytischtennis.de changes weekly — cache aggressively and scrape
incremental deltas only.
"""

import asyncio
import random
import re
import time
from typing import Any

from .session_store import DEFAULT_SESSION_PATH, load_storage_state, to_cookie_jar

# Throttle window in seconds (uniform between min/max).
REQUEST_DELAY_MIN = 3.0
REQUEST_DELAY_MAX = 5.0

# mytt's /api endpoints answer unauthenticated requests with HTTP 200 and an
# auth-error body (verified live 2026-12 on /api/ttr/history/NU7535).
_AUTH_ERROR_RE = re.compile(
    r'"(?:code|message|details)"\s*:\s*"(PT403|Not authorized|Not logged in)"'
)

# Process-wide throttle state: one budget per host across all client instances.
_last_request_at: float | None = None


class CaptchaBlocked(RuntimeError):
    """Raised when mytischtennis.de serves a captcha/challenge response."""


class RateLimited(RuntimeError):
    """The server answered 429; the advertised Retry-After is in the message."""


class SessionExpired(RuntimeError):
    """A 200 response carried mytt's auth-error body — re-login required."""


class MyTTHttpClient:
    """Cookie-aware, rate-limited, TLS-impersonating client for mytischtennis.de."""

    def __init__(
        self,
        storage_state_path: Any | None = None,
        delay_min: float = REQUEST_DELAY_MIN,
        delay_max: float = REQUEST_DELAY_MAX,
        impersonate: str = "chrome",
    ) -> None:
        try:
            from fastreq import FastRequests
        except ImportError as e:  # pragma: no cover - optional extra
            raise ImportError(
                "The scrape client needs the 'fastreq' extra: uv sync --extra fastreq"
            ) from e

        self.delay_min = delay_min
        self.delay_max = max(delay_min, delay_max)

        state = (
            load_storage_state(storage_state_path)
            if storage_state_path
            else load_storage_state()
        )
        self._cookies = to_cookie_jar(state)

        # random_user_agent must stay off: impersonation pins the matching UA.
        self._client = FastRequests(
            backend="curl_cffi",
            impersonate=impersonate,
            cookies=self._cookies or None,
            random_user_agent=False,
            verbose=False,
            debug=False,
            follow_redirects=True,
            timeout=30.0,
        )

    @property
    def has_cookies(self) -> bool:
        return bool(self._cookies)

    async def _throttle(self) -> None:
        global _last_request_at
        if _last_request_at is not None:
            elapsed = time.monotonic() - _last_request_at
            remaining = random.uniform(self.delay_min, self.delay_max) - elapsed
            if remaining > 0:
                await asyncio.sleep(remaining)
        _last_request_at = time.monotonic()

    @staticmethod
    def looks_like_captcha(status_code: int, text: str, content_type: str = "") -> bool:
        """Heuristic: did the server return a captcha/blocked response?"""
        if status_code == 403:
            return True
        body_head = text[:2000].lower()
        markers = (
            "captcha-besta",  # "Captcha-Bestaetigung" (ß lowercases to itself)
            "captcha-bestä",  # "Captcha-Bestätigung ist erforderlich"
            "private-captcha",
            "just a moment",
            "cf-challenge",
        )
        return any(m in body_head for m in markers)

    @staticmethod
    def looks_like_auth_error(text: str) -> bool:
        """Heuristic: is this a 200 body that actually says 'not logged in'?"""
        return bool(_AUTH_ERROR_RE.search(text[:2000]))

    @staticmethod
    def _warn_low_budget(headers: Any) -> None:
        """Report the server's remaining rate-limit budget when it runs low."""
        m_r = re.search(r"\br=(\d+)", headers.get("ratelimit", ""))
        m_q = re.search(r"\bq=(\d+)", headers.get("ratelimit-policy", ""))
        if m_r and m_q and int(m_r.group(1)) * 10 < int(m_q.group(1)):
            print(
                f"⚠ mytt rate-limit budget low: {headers.get('ratelimit')!r} "
                f"(policy {headers.get('ratelimit-policy')!r})"
            )

    @classmethod
    def _raise_on_block(cls, resp: Any, url: str, description: str) -> None:
        """Raise on captcha, 429, or a 200-with-auth-error body."""
        headers = resp.headers
        if cls.looks_like_captcha(
            resp.status_code, resp.text, headers.get("content-type", "")
        ):
            raise CaptchaBlocked(
                f"Captcha/challenge served while fetching {description or url} "
                f"(status {resp.status_code}). Stopping — refresh session/retry later."
            )
        if resp.status_code == 429:
            retry_after = headers.get("retry-after", "")
            raise RateLimited(
                f"429 rate-limited on {description or url} "
                f"(Retry-After: {retry_after or 'unknown'}). Stop and retry later."
            )
        if resp.status_code == 200 and cls.looks_like_auth_error(resp.text):
            raise SessionExpired(
                f"Session expired (200 with PT403 auth error) while fetching "
                f"{description or url}. Re-login required."
            )
        cls._warn_low_budget(headers)

    async def get(self, url: str, description: str = "") -> Any:
        """GET a URL with throttling; raises on captcha/429/expired session.

        Returns a fastreq NormalizedResponse, or None on connection errors.
        """
        from fastreq import ReturnType

        await self._throttle()
        try:
            async with self._client:
                resp = await self._client.request(url, return_type=ReturnType.RESPONSE)
        except Exception as e:  # transport errors
            print(f"✗ Error fetching {description or url}: {e}")
            return None

        self._raise_on_block(resp, url, description)
        print(
            f"GET {url} -> {resp.status_code}"
            + (f" ({description})" if description else "")
        )
        return resp

    async def request(
        self,
        url: str,
        method: str = "GET",
        data: dict | None = None,
        description: str = "",
        headers: dict | None = None,
    ) -> Any:
        """Generic request (e.g. form POST to API endpoints) with throttling
        and captcha detection. Returns a fastreq NormalizedResponse or None."""
        from fastreq import ReturnType

        await self._throttle()
        try:
            async with self._client:
                kwargs: dict[str, Any] = {"return_type": ReturnType.RESPONSE}
                if method != "GET" and data is not None:
                    kwargs["data"] = data
                if headers is not None:
                    kwargs["headers"] = headers
                resp = await self._client.request(url, method=method, **kwargs)
        except Exception as e:
            print(f"✗ Error requesting {description or url}: {e}")
            return None

        self._raise_on_block(resp, url, description)
        print(
            f"{method} {url} -> {resp.status_code}"
            + (f" ({description})" if description else "")
        )
        return resp

    async def fetch_json_multipart(self, url: str, description: str = "") -> Any:
        """Fetch one of the _data= JSON endpoints; returns (data, remaining)."""
        from .utils import parse_multipart_json

        resp = await self.get(url, description)
        if resp is None or resp.status_code != 200:
            return None, None
        return parse_multipart_json(resp.text)

    # Convenience sync wrappers -------------------------------------------------

    def get_sync(self, url: str, description: str = "") -> Any:
        return asyncio.run(self.get(url, description))

    def fetch_json_multipart_sync(self, url: str, description: str = "") -> Any:
        return asyncio.run(self.fetch_json_multipart(url, description))


# Process-wide shared client, rebuilt when the stored session changes on disk.
_shared: MyTTHttpClient | None = None
_shared_state_mtime: float | None = None


def shared_client() -> MyTTHttpClient:
    """Process-wide client: one identity and throttle budget; rebuilt when the
    stored session file changes on disk (fresh cookies after a re-login)."""
    global _shared, _shared_state_mtime
    try:
        mtime = DEFAULT_SESSION_PATH.stat().st_mtime
    except OSError:
        mtime = 0.0
    if _shared is None or mtime != _shared_state_mtime:
        _shared = MyTTHttpClient()
        _shared_state_mtime = mtime
    return _shared
