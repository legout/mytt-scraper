#!/usr/bin/env python3
"""Live end-to-end test of the session-persisted login pipeline.

1. Browser login (Private Captcha auto-solves in headless Chromium)
2. Storage state persisted to .mytt-session/storage-state.json
3. Authenticated fetch of own community profile via MyTTHttpClient
   (fastreq/curl_cffi chrome impersonation, throttled)

Credentials come from .env (MYTT_USERNAME / MYTT_PASSWORD) — never printed.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from dotenv import load_dotenv

import os

load_dotenv()

from mytt_scraper.session_store import DEFAULT_SESSION_PATH, load_storage_state
from mytt_scraper.utils.auth import login_with_playwright


async def main() -> int:
    username = os.environ.get("MYTT_USERNAME", "")
    password = os.environ.get("MYTT_PASSWORD", "")
    if not username or not password:
        print("✗ MYTT_USERNAME / MYTT_PASSWORD not set in .env")
        return 2

    # Fresh login test: clear any stale state first
    if DEFAULT_SESSION_PATH.exists():
        DEFAULT_SESSION_PATH.unlink()
        print("Cleared previous stored session")

    print("=" * 60)
    print("STEP 1: Browser login (captcha auto-solve)")
    print("=" * 60)
    state = await login_with_playwright(username, password, headless=True)
    if state is None:
        print("✗ LOGIN FAILED")
        return 1

    cookies = state.get("cookies", [])
    print(f"Stored session: {len(cookies)} cookies")

    print()
    print("=" * 60)
    print("STEP 2: Reload persisted state from disk")
    print("=" * 60)
    reloaded = load_storage_state(DEFAULT_SESSION_PATH)
    names = sorted(str(c.get("name", "")) for c in (reloaded or {}).get("cookies", []))
    print(f"Reloaded {len(names)} cookies: {', '.join(names)}")

    print()
    print("=" * 60)
    print("STEP 3: Authenticated fetch via throttled client")
    print("=" * 60)
    from mytt_scraper.http_client import MyTTHttpClient

    client = MyTTHttpClient(delay_min=1.0, delay_max=2.0)
    from mytt_scraper.config import OWN_PROFILE_ENDPOINT

    data, remaining = await client.fetch_json_multipart(OWN_PROFILE_ENDPOINT, "own community profile")

    if data is None:
        print("✗ Authenticated fetch returned no data — session may not be valid")
        return 1

    print(f"✓ Profile data received, top-level keys: {list(data.keys())[:8]}")

    # Prove it's really authenticated content: look for personal markers
    import json

    text = json.dumps(data)[:200000]
    markers = [m for m in ("clubNr", "clubTtrRanking", "teamLeagueRanking", "personId") if m in text]
    print(f"✓ Personal-data markers found: {markers}")

    tables_dir = Path(__file__).parent.parent / "tables_live_test"
    from mytt_scraper.utils import extract_flat_tables

    tables = extract_flat_tables(data, remaining, backend="polars")
    for name, t in tables.items():
        print(f"  table '{name}': {t.shape[0]} rows x {t.shape[1]} cols")

    if not tables:
        print("(no tables extracted — check markers above)")

    print()
    print("LIVE PIPELINE: SUCCESS")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
