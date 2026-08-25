#!/usr/bin/env python3
"""Audit summary of mytt-scraper modules — findings from the 2026-08-25 review.

WORKING WELL (verified live):
- session_store: persisted login, freshness, cookie export. Solid.
- http_client: fastreq/curl_cffi, throttled, captcha detection. Solid.
- utils/auth: Private Captcha click+PoW flow. Live-verified.
- head_to_head: typed, tested, live-verified.
- table extraction + query layer (in_memory_tables, query_executor,
  query_model, table_provider): tested, TUI depends on them. Keep as-is.

BROKEN / LEGACY (candidates for rework):
1. scraper.py fetch_data(): legacy requests.Session path — no throttle,
   no impersonation (fingerprint mismatch vs browser login), no captcha
   detection, print-based errors. Works today but is the weak link that
   will get the session flagged. Should delegate to MyTTHttpClient.
2. player_search.py: works via API but bypasses http_client (raw
   requests), and _search_via_playwright is a pointless browser roundtrip
   that just calls _search_via_api anyway. run_*_mode() are interactive
   input() loops from an earlier era — belong in CLI/TUI, not library.
3. config.py: SEARCH_ENDPOINT + SEARCH_ENDPOINTS are stale/dead
   (untested URLs); OWN_PROFILE_ENDPOINT lacks the sub=history filter
   support; no HEAD_TO_HEAD_ENDPOINT constant (defined in module).

MISSING COVERAGE (discovered live, not yet in library):
A. History date-range filter: &from=YYYY-MM-DD&until=YYYY-MM-DD on the
   community endpoint. CRITICAL: embedded match details are capped at
   ~20 matches per payload; with quarterly windows you get FULL coverage
   (2008 H1: 13/13, H2: 16/16; full-year 2008 only 19/29). This unlocks
   all 1564 historical matches (only 24 reachable today).
B. /api/statistics/self/ttr-summary: maxTtr, maxTtrDate, qttrDate.
C. /api/head-to-head: now covered by head_to_head.py.
D. Player search pagination: page/pagesize params exist but library
   hardcodes pagesize=20, no page walking for common names.

RECOMMENDED PRIORITY:
1. history_fetcher: windowed full-history scraper using from/until
   (quarterly windows, dedupe by event_id) -> fixes the biggest data gap.
2. Migrate scraper.fetch_data + player_search onto MyTTHttpClient;
   delete _search_via_playwright; move interactive modes to scripts/.
3. ttr_summary() helper (tiny, free value).
4. Clean dead config entries; add endpoint constants.
"""
print(__doc__)
