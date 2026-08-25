"""Throttled HTTP client for mytt_scraper.

Uses `fastreq <https://github.com/legout/fastreq>`_ with the curl_cffi
backend (browser TLS/JA3 impersonation) so bulk scraping traffic looks like
a real Chrome client — matching the fingerprint of the Playwright login.

Features:
- cookie jar loaded from the persisted storage state (session continuity),
- polite throttling: ~1 request / 3–5 s with jitter,
- captcha / block detection: stops instead of hammering,
- fixed browser identity: no UA churn, impersonation supplies headers.

Data on mytischtennis.de changes weekly — cache aggressively and scrape
incremental deltas only.
"""

import asyncio
import random
import time
from typing import Any, Optional
from .session_store import load_storage_state, to_cookie_jar

# Throttle window in seconds (uniform between min/max).
REQUEST_DELAY_MIN = 3.0
REQUEST_DELAY_MAX = 5.0


class CaptchaBlocked(RuntimeError):
    """Raised when mytischtennis.de serves a captcha/challenge response."""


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
        self._last_request_at: float | None = None

        state = load_storage_state(storage_state_path) if storage_state_path else load_storage_state()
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
        if self._last_request_at is not None:
            elapsed = time.monotonic() - self._last_request_at
            remaining = random.uniform(self.delay_min, self.delay_max) - elapsed
            if remaining > 0:
                await asyncio.sleep(remaining)
        self._last_request_at = time.monotonic()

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

    async def get(self, url: str, description: str = "") -> Any:
        """GET a URL with throttling; raises CaptchaBlocked if challenged.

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

        if self.looks_like_captcha(resp.status_code, resp.text, resp.headers.get("content-type", "")):
            raise CaptchaBlocked(
                f"Captcha/challenge served while fetching {description or url} "
                f"(status {resp.status_code}). Stopping — refresh session/retry later."
            )

        print(f"GET {url} -> {resp.status_code}" + (f" ({description})" if description else ""))
        return resp

    async def request(
        self,
        url: str,
        method: str = "GET",
        data: Optional[dict] = None,
        description: str = "",
    ) -> Any:
        """Generic request (e.g. form POST to API endpoints) with throttling
        and captcha detection. Returns a fastreq NormalizedResponse or None."""
        from fastreq import ReturnType

        await self._throttle()
        try:
            async with self._client:
                kwargs: dict[str, Any] = {"return_type": ReturnType.RESPONSE}
                if method != "GET" and data is not None:
                    # fastreq's request() sends `data` only via its own param;
                    # pass through headers for form-encoded posts.
                    kwargs["data"] = data
                resp = await self._client.request(url, method=method, **kwargs)
        except Exception as e:
            print(f"✗ Error requesting {description or url}: {e}")
            return None

        if self.looks_like_captcha(resp.status_code, resp.text, resp.headers.get("content-type", "")):
            raise CaptchaBlocked(
                f"Captcha/challenge served while requesting {description or url} "
                f"(status {resp.status_code}). Stopping — refresh session/retry later."
            )

        print(f"{method} {url} -> {resp.status_code}" + (f" ({description})" if description else ""))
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
