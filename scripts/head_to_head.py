#!/usr/bin/env python3
"""Head-to-head query CLI built on the mytt_scraper library.

Usage:
    uv run python scripts/head_to_head.py <nu_person_id>   # e.g. 1031817 (Jens)
    uv run python scripts/head_to_head.py --search "Lorrmann, Jens"
    uv run python scripts/head_to_head.py --search "Lorrmann, Jens" --h2h 1031817

Requires a stored session (.mytt-session/) — see scripts/live_login_test.py.
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper import fetch_head_to_head, resolve_person_id


async def main() -> int:
    ap = argparse.ArgumentParser(description="mytischtennis.de head-to-head")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("nu_person_id", nargs="?", help="opponent NU person id, e.g. 1031817")
    g.add_argument("--search", metavar="NAME", help="resolve name to NU person id")
    ap.add_argument("--reverse", action="store_true", help="flip win/loss perspective")
    args = ap.parse_args()

    if args.search:
        print(f"Resolving '{args.search}' ...")
        candidates = await resolve_person_id(args.search)
        if not candidates:
            print("No players found.")
            return 1
        for pid, name, club in candidates:
            print(f"  {pid:>10}  {name:<30} {club}")
        print("\nRun again with an NU person id for the head-to-head.")
        return 0

    h2h = await fetch_head_to_head(args.nu_person_id)
    if not h2h.matches:
        print("No recorded matches.")
        return 0

    print(f"Head-to-head: {len(h2h.matches)} match(es)\n")
    for m in h2h.matches:
        own, other = (m.other_sets, m.own_sets) if args.reverse else (m.own_sets, m.other_sets)
        victor = "WIN " if own > other else "LOSS"
        games = ", ".join(
            f"{g.other}:{g.own}" if args.reverse else f"{g.own}:{g.other}" for g in m.games
        )
        print(f"{m.date.strftime('%d.%m.%Y')} | {m.kind:10s} | sets {own}:{other} {victor} | games: {games}")
    w, l = (h2h.losses, h2h.wins) if args.reverse else (h2h.wins, h2h.losses)
    print(f"\nBalance: {w} wins : {l} losses")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
