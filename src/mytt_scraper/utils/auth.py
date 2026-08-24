"""Authentication utilities for mytt_scraper.

Login flow (verified 2026-08 against mytischtennis.de):

- ``POST /login`` requires an ``xsrf`` token (embedded in the form HTML),
  email, password, and a Private Captcha solution.
- The captcha is a *proof-of-work* widget (``private-captcha`` web component,
  self-hosted at api.captcha.mytischtennis.de) that auto-solves in the
  browser once the form receives focus — no human interaction needed.
- The solution is written to a hidden input named after ``data-solution-field``
  (currently ``captcha``).

Strategy: browser is used for login only. The resulting storage state
(cookies) is persisted via :mod:`mytt_scraper.session_store` and reused by
the throttled requests client until it expires.
"""

import asyncio
import json
from typing import Any

from playwright.async_api import async_playwright

from ..config import BROWSER_CONTEXT, LOGIN_URL
from ..session_store import save_storage_state

# Wait budget for the private-captcha widget to finish its proof-of-work.
CAPTCHA_SOLVE_TIMEOUT_SECONDS = 30


async def _wait_for_captcha_solution(page: Any, timeout_s: int) -> bool:
    """Wait until the hidden captcha solution field has a non-empty value.

    Returns True if a solution appeared (or no captcha field exists),
    False on timeout.
    """
    async def solved() -> bool:
        return await page.evaluate(
            """() => {
                const el = document.querySelector('input[name="captcha"]');
                // No captcha field on this page variant -> treat as solved.
                return !el || (el.value && el.value.length > 0);
            }"""
        )

    deadline = asyncio.get_event_loop().time() + timeout_s
    while asyncio.get_event_loop().time() < deadline:
        try:
            if await solved():
                return True
        except Exception:
            pass  # page navigating; retry
        await asyncio.sleep(0.5)
    return False


def _extract_error(page: Any) -> str | None:
    """Best-effort extraction of a server-side error message from the page."""
    try:
        text = page.evaluate(
            """() => {
                const box = document.querySelector('[role="alert"], .error, .text-error');
                return box ? box.textContent.trim() : null;
            }"""
        )
        return text or None
    except Exception:
        return None


async def login_with_playwright(
    username: str,
    password: str,
    headless: bool = True,
    storage_state_path: Any | None = None,
) -> dict[str, Any] | None:
    """Perform an interactive-quality browser login and export the session.

    Focuses the login form so the Private Captcha widget auto-starts solving,
    waits for the proof-of-work solution, then submits.

    Args:
        username: Email/username for login.
        password: Password for login.
        headless: Run without a visible window.
        storage_state_path: Where to persist the exported storage state.
            Defaults to ``session_store.DEFAULT_SESSION_PATH``.

    Returns:
        The storage-state dict (cookies + origins) on success, None on failure.
    """
    print(f"Logging in as {username}...")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context(**BROWSER_CONTEXT)
        page = await context.new_page()

        try:
            print(f"Navigating to {LOGIN_URL}...")
            await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=30000)
            # React-router hydration: the private-captcha web component mounts late.
            await page.wait_for_selector("form input[name='email']", timeout=15000)

            print("Filling credentials and focusing form (starts captcha PoW)...")
            await page.fill("form input[name='email']", username)
            await page.fill("form input[name='password']", password)

            print(f"Waiting up to {CAPTCHA_SOLVE_TIMEOUT_SECONDS}s for captcha proof-of-work...")
            solved = await _wait_for_captcha_solution(page, CAPTCHA_SOLVE_TIMEOUT_SECONDS)
            if not solved:
                print("✗ Captcha did not solve in time — not submitting.")
                await browser.close()
                return None

            print("Captcha solved, submitting...")
            await page.click("form button[type='submit']")
            try:
                await page.wait_for_load_state("networkidle", timeout=20000)
            except Exception:
                pass

            current_url = str(page.url)
            print(f"URL after submit: {current_url}")

            cookies = await context.cookies()
            state = {
                "cookies": cookies,
                "origins": [],
                "mytt_saved_at": __import__("time").time(),
            }

            # Success heuristic: unauthenticated logins bounce to /?status=unauthenticated
            if "status=unauthenticated" in current_url:
                error = _extract_error(page)
                print(f"✗ Login failed ({error or 'redirected to unauthenticated page'})")
                await browser.close()
                return None

            if not cookies:
                print("✗ No cookies set after login")
                await browser.close()
                return None

            auth_cookies = [
                c
                for c in cookies
                if any(k in str(c.get("name", "")).lower() for k in ("session", "auth", "token"))
            ]
            print(f"✓ Login succeeded — {len(cookies)} cookies ({len(auth_cookies)} auth-related)")

            if storage_state_path is not None:
                save_storage_state(state, storage_state_path)
                print(f"Session saved to {storage_state_path}")
            else:
                save_storage_state(state)

            await browser.close()
            return state

        except Exception as e:
            print(f"✗ Error during login: {e}")
            try:
                await browser.close()
            except Exception:
                pass
            return None


def login(username: str, password: str, headless: bool = True, **kwargs: Any) -> bool:
    """Synchronous wrapper: login and persist the session storage state."""
    state = asyncio.run(login_with_playwright(username, password, headless=headless))
    return state is not None


def load_json(path: str) -> dict:
    """Small helper used by scripts/tests to inspect a saved state file."""
    with open(path) as f:
        return json.load(f)
