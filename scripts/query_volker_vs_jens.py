#!/usr/bin/env python3
"""Query: matches Volker Lorrmann vs Jens Lorrmann (dates + results)."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mytt_scraper.http_client import MyTTHttpClient
from mytt_scraper.config import OWN_PROFILE_ENDPOINT
from mytt_scraper.utils import extract_flat_tables


async def main() -> int:
    client = MyTTHttpClient(delay_min=3.0, delay_max=5.0)  # polite, single fetch anyway
    if not client.has_cookies:
        print("✗ No stored session — run scripts/live_login_test.py first")
        return 2

    data, remaining = await client.fetch_json_multipart(OWN_PROFILE_ENDPOINT, "own profile (match history)")
    if data is None:
        print("✗ Fetch failed — session may have expired; re-login needed")
        return 1

    tables = extract_flat_tables(data, remaining, backend="polars")
    matches = tables.get("ttr_history_matches")
    if matches is None or matches.height == 0:
        print("✗ No match history in response")
        return 1

    print(f"Total matches in history: {matches.height}")

    # All Lorrmann opponents (to catch name variants), excluding own entry
    lor = matches.filter(
        matches["other_person_name"].str.contains("Lorrmann", literal=True)
    )
    print(f"Matches vs any Lorrmann: {lor.height}")
    if lor.height:
        print("Opponent name variants found:", lor["other_person_name"].unique().to_list())

    jens = lor.filter(
        lor["other_person_name"].str.contains("Jens", literal=True)
    )
    print(f"\nMatches vs Jens Lorrmann: {jens.height}\n")

    cols = [
        "formattedEventDate", "event_name", "own_person_name", "other_person_name",
        "own_sets", "other_sets", "own_ttr", "other_ttr",
    ]
    avail = [c for c in cols if c in jens.columns]
    with Path("/tmp/jens_matches.csv").open("w") as f:
        jens.select(avail).write_csv(f)
    print(jens.select(avail))

    # wins/losses summary
    if jens.height:
        won = jens.filter(jens["own_sets"] > jens["other_sets"]).height
        lost = jens.filter(jens["own_sets"] < jens["other_sets"]).height
        print(f"\nBalance: {won} wins : {lost} losses for Volker")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
