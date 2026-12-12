# Scraping mytischtennis.de — state of the art + verified site facts

Research 2026-12-05. Live probes: 4 unauthenticated requests, honest UA, robots.txt allows all (`User-agent: * / Allow: /`).

> **Status 2026-12-05:** The search gap (broken `external_id` requirement) and the
> rate-limit gaps (per-instance throttling, ignored 429/`ratelimit`, undetected PT403)
> are fixed. Still open: response caching, verifying `/api/ttr/history/{nuid}` with a
> real login, and toolchain drift (`ruff`/`mypy` not in dev deps, `uv.lock` gitignored).

## Verified live facts (2026-12-05)

| Fact | Evidence |
|---|---|
| `POST /api/search/players` item fields | `club_name, dttb_player_id, firstname, internal_id, lastname, licence_club, person_id` — **no `external_id`, no TTR** |
| Search pagination | top level `total_count, pages_count, page, pagesize`; `pagesize` is echoed but **ignored** (asked 2, got all 59) |
| `internal_id` is the NU id | `"internal_id": "NU2111178"` — the id H2H needs, straight from search |
| `GET /api/ttr/history/{nuid}` exists, needs auth | unauth: HTTP **200** + `{"error":{"code":"PT403","details":"Not logged in","message":"Not authorized"}}` |
| Server advertises its budget | `ratelimit: "360-in-30min"; r=356; t=1780`, `ratelimit-policy: "360-in-30min"; q=360; w=1800` (IETF draft RateLimit format) |
| Site is under bot pressure | PrivateCaptcha (PoW) added Nov 2025; myTT statement: nu/click-TT interface is the bottleneck, they counter with rate limits + caching |
| Login flow (2026-12-12) | the cookie-consent banner is injected a few seconds after the login form and overlays it: a click on the captcha widget then hits the overlay and the form disappears. Reject consent first, reload, then fill. The captcha solution input (`captcha`) only appears once the proof-of-work is done; the form has two submit buttons (Einloggen / Registrieren) |
| Own history endpoint | `/rankings/ttr-historie?show=everything&match-filter=all&from=…&until=…&_data=routes%2F%24`; ~20 embedded matches per window, the walker bisects truncated windows; full career (2005–2026, 1,582 matches) in ~135 requests without a 429 |
| Legal history | Forum reports myTT sent cease-and-desist letters to community projects that stored scraped data; TTR values live behind login |

## Prior art: how other apps get myTT data (researched 2026-12-12)

| App | Platform | Where the fetch runs | Login handling | Storage |
|---|---|---|---|---|
| **TT Play** (Peter Kreinz, since 04/2026) | native iOS | on the device, "the same way a browser loads it" | official myTT login page in a WebView; the app never sees the password; only the session cookie is kept, in the iOS Keychain | fetched data only on the device; favourites/notes in the user's private iCloud; no backend for data (only Firebase Remote Config for app config, TelemetryDeck for pseudonymous screen counts) |
| **myTTR** (Jürgen Melzer, since 2013, Android) | native Android | on the device, HTML scraping with Apache HttpClient and a desktop Firefox UA | the app itself POSTs username + password to the login form; credentials kept in a local SQLite table for automatic re-login | on the device; source code was open (fork: github.com/docpitz/myTTR, state 2020) |
| **playTT** (Matthäus Beyrle) | server web app / PWA (Rails) | on its own server | own playTT accounts; no myTT login | central server database; data source is the public click-TT tournament data for the TT-Race series in Bavaria and BaWü, not personal myTT data |

Takeaways:

- The established pattern for personal myTT data (TTR history) is **fetch on the user's device with the user's own session**: no central copy of third-party data, no server holding myTT credentials, and the request volume per user stays tiny. TT Play states this as its legal basis (user-initiated, own session, local-only storage).
- A central server that stores scraped data (playTT) only shows **public** data (tournament lists, results).
- myTTR shows the cost of HTML scraping: it broke whenever myTT changed pages (forum threads 2015 ff.), and it stores passwords on the device. TT Play's WebView login avoids both the password storage and our Playwright/captcha problem: the user solves the captcha himself.
- Consequence for mytt-web as a multi-user PWA: a browser PWA cannot do what the native apps do — mytischtennis.de sends no `Access-Control-Allow-Origin` and answers a CORS preflight with 400 (verified 2026-12-12), so browser JavaScript from another origin cannot read its responses at all, and a PWA needs a server-side proxy. That brings back exactly the server-held session the native apps avoid. Single-user (current plan) is unaffected.

## Best-practice rules that apply here

1. **Use the site's own data endpoints, not the DOM.** Remix/React Router exposes loaders as `?_data=<routeId>` / `.data`; that is what this repo already does. Prefer dedicated JSON APIs (`/api/...`) over the generic route payload where one exists. Sources: dataresearchtools.com (2026), hacktricks.wiki SSR meta-frameworks, goodturn.ai turbo-stream notes.
2. **Keep one identity.** UA, TLS fingerprint and HTTP/2 settings must agree; do not solve a challenge in a browser and replay the cookie through a stack that fingerprints differently. `impersonate="chrome"` is a rolling alias — a pinned UA (Chrome 131) can drift out of sync with it. Sources: crawlora.net, botcloud.dev JA4, rq4.dev.
3. **Rate limit per host, from the server's own numbers.** Honor `RateLimit`/`Retry-After`; exponential backoff with full jitter; stop after ~3 consecutive 403/429 instead of escalating. Sources: scrapingbee.com (2026), scrapeshop.com.
4. **Fetch once, parse forever.** Raw responses in a content-addressed store, conditional revalidation (ETag/Last-Modified), resumable frontier. Data here changes weekly — a TTL cache is the cheapest politeness measure. Sources: github.com/sarthak213/harvester, requestautomation.org.
5. **Drift detection is not schema validation.** Canary fields (2–3 per endpoint), item-count and response-size distributions, per-field null rates; degrade and flag instead of throwing. A `200` with an error body (PT403) is exactly this class. Source: truescrape.com.
6. **Test offline, check live out of band.** Fixtures as raw bytes with a sidecar (url, fetched_at, content_type); cassettes for flows; a small scheduled live contract check outside CI. Sources: simpleprog.com, quantaintelligence.ai.
7. **Minimize personal data.** Names, clubs and TTR values of third parties are personal data; scraping behind a login is the higher-risk pattern; robots.txt permission is not ToS permission. Sources: scrapingbee.com, use-apify.com.

## Gaps in this repo, mapped to the rules

- **Search is broken** (rule 1): `_parse_search_api_player` requires `external_id`, which the API no longer returns, so every hit is dropped. `resolve_person_id` spends 5 profile requests + regex to obtain an NU id the search API already returns as `internal_id`.
- **Rate limiting is wrong** (rule 3): fixed 3–5 s delay ≈ 360–600 requests per 30 min against an advertised 360; no 429 path (only 403 counts as blocked); `RateLimit` header ignored; the throttle is per client instance and every call site builds a new client, so there is no global budget.
- **No cache** (rule 4): every TUI session re-fetches everything; the history walk is hundreds of requests. `/api/ttr/history/{nuid}` may replace the whole windowed bisection walker with one request — verify with a fresh login.
- **Session validity is not checked** (rule 5): `is_fresh` only looks at age; a 200-with-PT403 body passes as data. Cookie jar is a static dict loaded once, and `async with self._client` per request discards `Set-Cookie` updates.
- **Three parsers for one payload format**: `utils/helpers.parse_multipart_json` (brace scanner), `scraper._extract_ttr_history` (regex fallback), `history.parse_history_blob` (`raw_decode`).
- **Broken library paths**: `run_external_profile()` / `run_multiple_profiles()` test `self.session.cookies`, which nothing ever fills, so they always return `None`; `run_own_profile()` calls `login()` unconditionally and never reuses the stored session.
- **No fixtures**: all 135 tests are synthetic, so parser drift cannot be caught by the suite.
- **Toolchain drift**: `ruff` and `mypy` are not in the dev group (AGENTS.md quick commands fail); bare `uv run pytest` dies on `scripts/live_login_test.py` (missing `dotenv`); `uv.lock` is gitignored; `.tf/knowledge/baselines/*` referenced by PROJECT.md does not exist; all 6 open tickets belong to the removed StarHTML web UI.
