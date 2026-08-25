#!/usr/bin/env python3
"""Head-to-head query: Volker vs another player via mytt's /api/head-to-head.

Usage:
    uv run python scripts/head_to_head.py <other_person_id> [--reverse]

--reverse flips perspective (reports from the other player's view).
Requires a stored session (.mytt-session/) — see scripts/live_login_test.py.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.http_client import MyTTHttpClient

API = "https://www.mytischtennis.de/api/head-to-head"


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("other_user", help="opponent person id, e.g. 1031817")
    ap.add_argument("--reverse", action="store_true", help="flip win/loss perspective")
    args = ap.parse_args()

    client = MyTTHttpClient(delay_min=3.0, delay_max=5.0)
    if not client.has_cookies:
        print("✗ No stored session — run scripts/live_login_test.py first")
        return 2

    from fastreq import ReturnType

    await client._throttle()
    async with client._client:
        r = await client._client.request(
            API,
            method="POST",
            data={"other_user": args.other_user},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Referer": "https://www.mytischtennis.de/community/external-profile",
            },
            return_type=ReturnType.RESPONSE,
        )
    if r.status_code != 200:
        print(f"✗ API returned {r.status_code}")
        return 1

    matches = json.loads(r.text).get("data", [])
    if not matches:
        print("No recorded matches.")
        return 0

    print(f"Head-to-head: {len(matches)} match(es)\n")
    won = lost = 0
    for m in matches:
        sp = m.get("set_points", {})
        own, other = sp.get("own", 0), sp.get("other", 0)
        if args.reverse:
            own, other = other, own
        victor = "WIN" if own > other else "LOSS"
        won, lost = won + (own > other), lost + (own < other)
        sets = ", ".join(
            (f"{s['other']}:{s['own']}" if args.reverse else f"{s['own']}:{s['other']}")
            for s in m.get("sets", [])
        )
        print(f"{m.get('formattedScheduled')} | {m['type']:10s} | sets {own}:{other} {victor} | games: {sets}")
    print(f"\nBalance: {won} wins : {lost} losses")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
