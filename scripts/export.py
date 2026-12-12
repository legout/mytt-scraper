#!/usr/bin/env python3
"""Export the own TTR history for mytt-web (JSON file and/or PocketBase).

Usage:
    uv run python scripts/export.py --json out/mytt-export.json [--since 2025-07-01]
    uv run python scripts/export.py --pb            # incremental, PocketBase from env
    uv run python scripts/export.py --pb --full     # whole career again

Needs a fresh stored session (.mytt-session/); --login creates one from
MYTT_USERNAME / MYTT_PASSWORD in the environment (never passed as arguments).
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
        help="browser login from env MYTT_USERNAME/MYTT_PASSWORD first",
    )
    args = ap.parse_args()
    if not (args.json or args.pb):
        ap.error("choose --json PATH and/or --pb")

    if args.login:
        from mytt_scraper.utils.auth import login

        user, pw = os.environ.get("MYTT_USERNAME"), os.environ.get("MYTT_PASSWORD")
        if not (user and pw):
            print("MYTT_USERNAME / MYTT_PASSWORD not set", file=sys.stderr)
            return 2
        if not login(user, pw, headless=True):
            print("login failed", file=sys.stderr)
            return 1
    if not is_fresh(load_storage_state()):
        print(
            "No fresh session in .mytt-session/ — run with --login first.",
            file=sys.stderr,
        )
        return 2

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
