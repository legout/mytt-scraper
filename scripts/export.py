#!/usr/bin/env python3
"""Export the own TTR history for mytt-web (JSON file and/or PocketBase).

Usage:
    uv run python scripts/export.py --json out/mytt-export.json [--since 2025-07-01]
    uv run python scripts/export.py --pb            # incremental, PocketBase from env
    uv run python scripts/export.py --pb --full     # whole career again

Uses the stored session (.mytt-session/). With --login it logs in from
MYTT_USERNAME / MYTT_PASSWORD (environment only) when there is no fresh
session or mytt reports it expired — so a daily run logs in only when needed.
PocketBase: MYTT_PB_URL, MYTT_PB_EMAIL, MYTT_PB_PASSWORD (superuser).
"""

import argparse
import asyncio
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.export import PocketBase, fetch_payload, incremental_since, write_json
from mytt_scraper.http_client import SessionExpired
from mytt_scraper.session_store import is_fresh, load_storage_state


def main() -> int:
    ap = argparse.ArgumentParser(description="mytt-web export")
    ap.add_argument("--json", type=Path, help="write the payload to this file")
    ap.add_argument(
        "--pb", action="store_true", help="upsert into PocketBase (env MYTT_PB_*)"
    )
    ap.add_argument(
        "--since",
        type=date.fromisoformat,
        help="fetch from this date (default: incremental / full)",
    )
    ap.add_argument(
        "--full", action="store_true", help="fetch the whole career, ignore last sync"
    )
    ap.add_argument(
        "--login",
        action="store_true",
        help="browser login from env MYTT_USERNAME/MYTT_PASSWORD when needed",
    )
    args = ap.parse_args()
    if not (args.json or args.pb):
        ap.error("choose --json PATH and/or --pb")

    def login_from_env() -> bool:
        from mytt_scraper.utils.auth import login

        user, pw = os.environ.get("MYTT_USERNAME"), os.environ.get("MYTT_PASSWORD")
        if not (user and pw):
            print("MYTT_USERNAME / MYTT_PASSWORD not set", file=sys.stderr)
            return False
        return login(user, pw, headless=True)

    if not is_fresh(load_storage_state()):
        if not args.login:
            print(
                "No fresh session in .mytt-session/ — run with --login.",
                file=sys.stderr,
            )
            return 2
        if not login_from_env():
            print("login failed", file=sys.stderr)
            return 1

    pb = None
    if args.pb:
        try:
            pb = PocketBase(
                os.environ["MYTT_PB_URL"],
                os.environ["MYTT_PB_EMAIL"],
                os.environ["MYTT_PB_PASSWORD"],
            )
        except KeyError as e:
            print(f"missing env {e}", file=sys.stderr)
            return 2

    since = args.since
    if since is None and not args.full and pb is not None:
        since = incremental_since(pb.last_sync())
    print(f"Fetching history from {since or 'career start'} ...")
    try:
        payload = asyncio.run(fetch_payload(since))
    except SessionExpired:
        # the stored session died server-side before its age limit: re-login once
        if not args.login:
            print("Session expired — run with --login.", file=sys.stderr)
            return 2
        print("Session expired — logging in again.")
        if not login_from_env():
            print("login failed", file=sys.stderr)
            return 1
        payload = asyncio.run(fetch_payload(since))
    print(f"{len(payload['events'])} events, {len(payload['matches'])} matches")

    if args.json:
        write_json(payload, args.json)
        print(f"✓ wrote {args.json}")
    if pb is not None:
        print(f"✓ upserted {pb.push(payload)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
