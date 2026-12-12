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

from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

from ..config import BROWSER_CONTEXT, LOGIN_URL
from ..session_store import save_storage_state

# Wait budget for the private-captcha widget to finish its proof-of-work.
CAPTCHA_SOLVE_TIMEOUT_SECONDS = 30


async def _wait_for_captcha_solution(page: Any, timeout_s: int) -> bool:
    """Wait until the captcha is fully solved *and clicked*.

    The Private Captcha widget auto-solves its proof-of-work on form focus,
    but mytischtennis.de additionally requires ``captcha_clicked=true`` —
    a real click on the widget element — or the server rejects the login
    with "Captcha-Bestätigung ist erforderlich".

    Returns True when ready to submit (or no captcha field exists),
    False on timeout.
    """

    async def state() -> dict:
        return await page.evaluate(
            """() => {
                const sol = document.querySelector('input[name="captcha"]');
                const clicked = document.querySelector('input[name="captcha_clicked"]');
                const has_widget = !!document.querySelector('.private-captcha');
                return {
                    has_widget,
                    // the solution input only appears once the PoW is done
                    // (verified 2026-12): a missing input means "not yet"
                    solved: has_widget ? !!(sol && sol.value) : true,
                    clicked: !clicked || clicked.value === 'true',
                };
            }"""
        )

    # 1. Wait for the proof-of-work solution (widget auto-starts on focus).
    deadline = asyncio.get_event_loop().time() + timeout_s
    solved = False
    while asyncio.get_event_loop().time() < deadline:
        try:
            st = await state()
            if not st["has_widget"] or st["solved"]:
                solved = True
                break
        except Exception:
            pass  # page navigating; retry
        await asyncio.sleep(0.5)
    if not solved:
        return False

    # 2. Click the widget so captcha_clicked flips to true (server-side
    #    interaction proof). Poll briefly: the click registers near-instantly.
    try:
        st = await state()
        if st["has_widget"] and not st["clicked"]:
            widget = page.locator(".private-captcha")
            await widget.scroll_into_view_if_needed()
            box = await widget.bounding_box()
            if box:
                await page.mouse.click(
                    box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                )
    except Exception as e:
        print(f"Warning: captcha widget click failed: {e}")

    click_deadline = asyncio.get_event_loop().time() + 10
    while asyncio.get_event_loop().time() < click_deadline:
        try:
            st = await state()
            if st["clicked"]:
                return True
        except Exception:
            pass
        await asyncio.sleep(0.3)
    return False


async def _extract_error(page: Any) -> str | None:
    """Best-effort extraction of a server-side error message from the page."""
    try:
        text = await page.evaluate(
            """() => {
                const box = document.querySelector('[role="alert"], .error, .text-error');
                return box ? box.textContent.trim() : null;
            }"""
        )
        return text or None
    except Exception:
        return None


async def _wait_for_settled_url(
    page: Any, want_path: str, timeout_s: int, context: Any = None
) -> str:
    """Wait until page URL stops changing or reaches ``want_path``.

    Success (URL contains ``want_path``) returns as soon as seen. Otherwise
    the last URL after ~4s of stability is returned, so a transient
    intermediate redirect (the login SPA bounces through
    ``/?status=unauthenticated`` for ~3s even on success) is never mistaken
    for the final state. If a browser ``context`` is given, the appearance
    of an auth cookie also counts as settled-success.
    """
    deadline = asyncio.get_event_loop().time() + timeout_s
    last_url = str(page.url)
    stable_since = asyncio.get_event_loop().time()
    while asyncio.get_event_loop().time() < deadline:
        await asyncio.sleep(0.3)
        url = str(page.url)
        now = asyncio.get_event_loop().time()
        if want_path in url:
            return url
        if context is not None:
            try:
                names = [str(c.get("name", "")) for c in await context.cookies()]
                if any("auth-token" in n for n in names):
                    # Auth cookie is set: login succeeded. Give the SPA a
                    # moment to finish its client-side reroute, but do not
                    # let the transient bounce URL escape as the verdict.
                    reroute_deadline = now + 5.0
                    while asyncio.get_event_loop().time() < reroute_deadline:
                        await asyncio.sleep(0.3)
                        if want_path in str(page.url):
                            break
                    return str(page.url)
            except Exception:
                pass
        if url != last_url:
            last_url = url
            stable_since = now
        elif now - stable_since >= 4.0:
            return last_url  # settled on a non-success URL
    return last_url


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

            # The cookie-consent overlay (since 2026-12) sits on top of the login
            # modal: a click on the captcha widget lands on the overlay and the
            # page re-renders without the form. Reject all, then reload.
            # The banner is injected a few seconds after the form appears.
            reject = page.get_by_role("button", name="Alles ablehnen").first
            try:
                await reject.wait_for(state="visible", timeout=8000)
            except PlaywrightTimeout:
                reject = None  # no banner (consent cookie already set)
            if reject is not None:
                await reject.click()
                await page.wait_for_timeout(1500)
                await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=30000)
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
            # the form has two submit buttons (Einloggen / Registrieren)
            await page.locator("form button[type='submit']", has_text="Einloggen").click()

            # After submit the SPA briefly bounces through
            # /?status=unauthenticated before client-rerouting to /community
            # on success (~2-3s). Wait for the URL to settle instead of
            # sampling the transient bounce.
            current_url = await _wait_for_settled_url(
                page, want_path="/community", timeout_s=20, context=context
            )

            cookies = await context.cookies()
            state = {
                "cookies": cookies,
                "origins": [],
                "mytt_saved_at": __import__("time").time(),
            }

            # Success heuristic: unauthenticated logins bounce to /?status=unauthenticated
            if "status=unauthenticated" in current_url:
                error = await _extract_error(page)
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
