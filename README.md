# ZONEFLOW — local personal-use terminal

A self-hosted, personal-use build of a one-screen F&O terminal: it ranks the NSE F&O universe by
clean one-directional strength, detects order-block zones on finished 5-minute candles, draws the
zone / invalidation level / liquidity targets / liquidity pools / reward-to-risk, and wraps it in a
market picture, sector flow, a continuously updating live news desk, trading journal, short lessons,
community board and admin console.

Built from scratch with **FastAPI + Jinja2 + lightweight-charts + SQLite**. It opens straight into
a single local workspace — **no login, no accounts, no payments** — and can run immediately on the
built-in simulator (no credentials) or on the free **Upstox** market-data API.

> Personal use only. This is a research/learning tool, **not investment advice**. It does not
> predict markets. Simulated results are not real fills, and simulated headlines are synthetic.
> If you redistribute anything, keep the original copy original and respect Upstox's API terms.

---

## Quick start (simulator, zero credentials)

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env      # optional — sensible defaults work without it
python -m uvicorn app.main:app --port 8000
```

Open <http://127.0.0.1:8000>. Click **Open terminal** (or go to `/app`) — there is no sign-in step.
A persistent local admin profile is created automatically in the SQLite database on first run and
every feature is unlocked for it.

The simulated session follows the IST clock: before 09:15 it shows the previous weekday's full
session; during market hours it advances with the tick schedule; after 15:30 it is closed. Use the
replay slider to scrub any minute from 09:20 onward.

### Live news desk

`GET /news` (and a preview section on the home page) shows headlines that are generated
mechanically by the engine from the same readings as the boards: breadth, sector flow,
clean-strength leaders, picks, active order blocks and event-risk flags. They refresh
continuously — the scheduler publishes a `news` event over SSE (`/api/stream`) and the pages also
poll `/api/news`. When `OB_DATA_PROVIDER=mock` every item is flagged `simulated` in the API and
labelled as such on screen. No third-party news wire is used.

---

## Using a real feed: Upstox (free)

The feed layer is pluggable (`app/engine/upstox.py`, selected by `OB_DATA_PROVIDER`). If the Upstox
provider fails to initialise, the app logs a warning and falls back to the simulator.

1. Create a free Upstox developer app and generate an access token for the day.
2. Put it in `.env`:
   ```ini
   OB_DATA_PROVIDER=upstox
   UPSTOX_ACCESS_TOKEN=eyJ...
   ```
3. Build the instrument-key map once (resolves NSE F&O trading symbols to Upstox instrument keys):
   ```powershell
   python scripts/fetch_upstox_universe.py
   ```
   This writes `data/universe_upstox.json`. Re-run it when the F&O list changes.
4. Start the app. The top bar shows `Upstox` instead of `Simulated`. Daily history (ADR, previous
   day, pivots) is loaded through the historical candle API; intraday bars are polled via the
   OHLC/intraday endpoint (`UPSTOX_POLL_SECONDS`, default 20s).

Notes:
- Upstox tokens expire daily; refresh the token and restart.
- Replay needs stored intraday bars. With the live Upstox provider `supports_replay` is `False`, so
  the slider is hidden and `?minute=` is rejected with `400`. Use the simulator to exercise replay.
- Other brokers (Angel One SmartAPI, Dhan) can be added as another provider exposing the same
  interface as `MockProvider` / `UpstoxProvider` (`load()`, `refresh()`, `status()`).
- With a live feed the news desk headlines are derived from that feed and are marked as
  engine-generated readings, not third-party reporting.

---

## What the engine does

All logic is in `app/engine/` and is independent of any third-party site.

| Step | Rule |
| --- | --- |
| Universe | NSE F&O stock list (201 names seeded, sector + ADR + base price). |
| Strength | Net move from day open, divided by the stock's average daily range % over ~35 sessions. |
| One-directional gate | Favourable excursion must be **> 2×** the adverse excursion, else the stock is "not clean". |
| Ranking clock | ADR is fixed after 09:20 IST; ranking starts at minute 5 (09:20). Opening moves don't count. |
| Boards | Top 20 per side (bullish / bearish) — 1-minute refresh cadence. |
| Picks | Top 3 per side, max 2 per sector, event-risk names excluded. |
| Event risk | Gap ≤ −4% or ≥ +4% (4.6% upper bound) or strength ≥ 4.0 → flagged, no levels. |
| Order block | On finished 5-min candles: a close beyond the prior 12-candle extreme, the last opposite candle within 5 bars, zone = that candle's **body**, displacement ≥ 1.0× average 5-min range or a fair-value gap. Invalidated on a 5-min close beyond the far edge. |
| Levels (bull) | `Z` = zone high, `S1` = stop a buffer beyond the zone, `R1`/`R2` = resting liquidity above. |
| Levels (bear) | `Z` = zone low, `R1` is the stop label, `S1`/`S2` are targets below; liquidity `R2–R4` pools sit beyond invalidation. |
| Liquidity levels | Derived from day open, gap fill and swing points on the far side of invalidation (`setup.liquidity`). |
| Fallbacks | Missing targets fall back to 1.5× / 2.5× risk from Z. |
| R:R | `(t2 − z) / risk`. |
| News desk | `app/engine/news.py` turns the snapshot above into rotating plain-English headlines, capped at 48 items / 72 hours. |

The chart in the stock sheet uses **lightweight-charts v4.2.3** (vendored at
`app/static/js/lightweight-charts.js`) with a synced canvas overlay that paints zones, the active
setup, VWAP and liquidity pools.

---

## Project layout

```
app/
  main.py            FastAPI app: pages, JSON API, SSE stream, scheduler, admin, local workspace
  config.py          env + tunables + news desk settings
  db.py              SQLite schema/seeding (thread-local sqlite3)
  auth.py            persistent local admin profile + CSRF helpers
  content.py         original copy for about + legal + contact pages
  seed_data.py       201 F&O symbols + original journal articles / lessons / FAQ
  engine/
    core.py          analysis pipeline (strength, zones, levels, setup, R:R)
    market.py        MarketEngine (snapshot/detail/replay cache), MockProvider, SSE EventBus
    mockfeed.py      deterministic simulated sessions + intraday generator
    upstox.py        UpstoxProvider (REST daily + intraday polling)
    news.py          live news desk: rotating headlines from snapshot readings
  templates/         Jinja2: marketing site (home, news, blog, legal) + app workspace
  static/css|js|img ui.css / site.css / app.css, ui.js / site.js / chart.js / app.js, favicon
scripts/
  fetch_upstox_universe.py   builds data/universe_upstox.json via Upstox instruments API
  test_engine.py             engine sanity checks
data/                SQLite database (created on first run), Upstox key map
```

### Routes at a glance

- Public site: `/`, `/news`, `/blog`, `/blog/{slug}`, `/about`, `/bio`, `/terms`, `/privacy`,
  `/disclosures`, `/contact`
- App workspace (always open, single local admin): `/app` (terminal), `/app/journal`,
  `/app/learn`, `/app/community`, `/app/settings`, `/app/admin` (content + moderation console)
- Market / news API: `GET /api/market/status`, `GET /api/news[?limit=n]`,
  `GET /api/board[?minute=k]`, `GET /api/stock/{symbol}[?minute=k]`, `GET /api/stream` (SSE:
  `update` and `news` events)
- Workspace APIs: journal CRUD (`/api/journal`), lessons + progress (`/api/videos`), community
  (posts/likes/comments), profile (`/api/settings/profile`)
- Admin APIs under `/api/admin/*`: overview, blog CRUD, lessons CRUD, community moderation
- Removed in this build: `/updates`, `/testimonials`, `/login`, `/checkout`, `/refund`, Google
  OAuth, OTP/session/checkout endpoints, testimonials and changelog admin tabs.

All state-changing API calls require the double-submit CSRF header (`X-CSRF-Token`, read from the
`ob_csrf` cookie); the front-end `OB.api` helper adds it automatically.

---

## Configuration reference

| Variable | Default | Purpose |
| --- | --- | --- |
| `OB_DATA_PROVIDER` | `mock` | `mock` or `upstox` |
| `UPSTOX_ACCESS_TOKEN` | — | Upstox daily access token |
| `UPSTOX_POLL_SECONDS` | `20` | Intraday poll interval when live |
| `OB_TICK_SECONDS` | `15` | Engine + news refresh interval (min 5) |
| `OB_DB_PATH` | `data/zoneflow.db` | SQLite location |

`.env` is read from the project root on startup (real environment variables take precedence).

---

## Sanity checks

```powershell
python scripts/test_engine.py
python -m uvicorn app.main:app --port 8000
# then in another shell
Invoke-RestMethod http://127.0.0.1:8000/healthz
Invoke-RestMethod http://127.0.0.1:8000/api/news
```

---

## Limits & disclaimer

- The simulator is **synthetic** data with deterministic per-symbol regimes; it exists so the whole
  product works without credentials and so replay is reproducible. News headlines in this mode are
  synthetic too and are labelled `simulated`.
- The Upstox provider follows the public v2 API shape but is untested against a live token in this
  build; verify field names and rate limits when you connect it.
- The live news desk is a mechanical summary of engine readings, not journalism or market reporting.
- No warranty. Markets involve risk; you are responsible for any decision you make.
=======
# Zone-Flow
a local, single-user F&amp;O trading terminal with clean-strength ranking, order-block zones, liquidity levels, a continuously updated engine-generated news desk, trading journal, lessons, and community board. FastAPI + SQLite + lightweight-charts. Runs instantly on a built-in market simulator - no login, no payments, no credentials required.



ZONEFLOW is a self-hosted, personal-use market terminal for NSE F&O. It ranks stocks by clean, one-directional strength; draws order-block zones, invalidation levels, liquidity pools, targets and reward-to-risk on finished 5-minute candles; and surfaces a continuously updating live news desk generated from the same engine readings. It also includes a trading journal, short lessons, a community board and an admin console.

Built with FastAPI, Jinja2, lightweight-charts and SQLite. It opens directly into a local workspace with no login, accounts or payments, and works out of the box on a deterministic built-in simulator (no market-data credentials needed). A free Upstox feed can be configured via .env. Simulated headlines and prices are clearly labelled as simulated.

Personal use only. Research and learning tool — not investment advice.
>>>>>>> 8cea4c72895bebd7a892355454ac918d03b17315
