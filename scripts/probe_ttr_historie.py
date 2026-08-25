#!/usr/bin/env python3
"""Probe ttr-historie coverage per window for a player-id."""

import asyncio
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.http_client import MyTTHttpClient

PLAYER_ID = "P7DF44815"  # Jens Lorrmann


async def main():
    c = MyTTHttpClient(delay_min=2.5, delay_max=4.0)
    windows = [
        ("2006-01-01", "2006-03-31"),
        ("2006-04-01", "2006-06-30"),
        ("2006-07-01", "2006-09-30"),
        ("2006-10-01", "2006-12-31"),
    ]
    for f, u in windows:
        url = (
            f"https://www.mytischtennis.de/rankings/ttr-historie?player-id={PLAYER_ID}"
            f"&show=everything&match-filter=all&from={f}&until={u}&_data=routes%2F%24"
        )
        r = await c.get(url, f"{f[:7]}")
        if r is None:
            continue
        seen = set()
        for pos in [m.start() for m in re.finditer(r'data:\{"', r.text)]:
            blob, _ = json.JSONDecoder().raw_decode(r.text[pos + 5:])
            for k, v in blob.items():
                if k in seen or not (isinstance(v, dict) and isinstance(v.get("event"), list)):
                    continue
                seen.add(k)
                evs = v["event"]
                mc = sum(e.get("match_count") or 0 for e in evs)
                emb = sum(len(e.get("match") or []) for e in evs)
                verdict = "FULL" if emb >= mc else "PARTIAL"
                print(f"{f[:7]}: {len(evs)} events claimed={mc} embedded={emb} {verdict}")


if __name__ == "__main__":
    asyncio.run(main())
