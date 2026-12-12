# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Snapshot model, decided with the user:

- `mytt export` in this Python repo pushes scraped data into PocketBase (credentials from env/local config, never in the repo).
- PocketBase hosts auth, data (SQLite) and the static frontend in one binary.
- Frontend: static HTML + the PocketBase JS SDK; plain JS, Alpine.js only if declarative bindings are needed. Datastar was considered and rejected (PocketBase speaks JSON, not HTML fragments).
- Reachable only inside the user's Tailscale network; not public, not GitHub Pages.

## Users

One player (the owner): a German amateur table-tennis player with a long competitive history on mytischtennis.de. Uses the web app mainly on the phone, in the hall or on the go: short sessions, often one hand.

## Product Purpose

Long-term analysis of the player's own career. Success: the player sees something about their own game they did not know before. Not a pre-match lookup tool and not a league/team manager (the TUI covers interactive scraping and lookups).

## Positioning

The data no generic stats app has: the full TTR history since 2008 with every match and every game score (about 1,500 matches, 18 seasons, about 300 opponents), complete head-to-head records, and the TTR system's expected result per match. "Expected vs. actual" — where the player over- or underperforms their rating — is the insight only this product can show.

## Operating Context

- German table-tennis league system: seasons (e.g. 2025/26), Kreisliga/Bezirksliga etc., Punktspiele, Pokal, Turniere.
- TTR / QTTR rating; rating change per match; expected win probability from the TTR formula.
- Matches are best of 5 games, games to 11.
- Data arrives as periodic snapshots from the scraper; the app never scrapes live.

## Capabilities and Constraints

- Data available: TTR history events (date, event, TTR before/after, delta, expected result), matches (opponent, opponent TTR, game scores, sets), head-to-head per opponent, TTR summary (max TTR + date, QTTR date), league table of the current season.
- Mobile-first; desktop is a side effect, not a target.
- Personal data of third parties (opponent names, clubs, ratings): app stays private behind PocketBase auth and Tailscale.
- Undecided: exact set of analysis screens beyond the career overview.

## Brand Commitments

- Colours classic and elegant, restrained — not poppy or loudly colourful (user, 2026-12-12). Replaces the earlier "grayscale + one accent only" default for this product.
- German UI copy.

## Evidence on Hand

- Real data via the scraper and the stored session (`src/mytt_scraper/history.py`, `head_to_head.py`, `statistics.py`).
- Mockups use synthetic data with invented names; no real opponent data in design artifacts.
- Rejected first round: `sketches/001–003` (generic dashboard looks, two of three desktop-only). Treat as anti-reference.

## Product Principles

1. Insight over inventory: every screen answers a question about the player's game; no walls of KPI cards.
2. Phone first: readable and usable one-handed at 390 px.
3. The career is a long story: time, seasons and rivals are the natural structure.
4. Quiet and private: no live scraping, no public exposure, no noise.
