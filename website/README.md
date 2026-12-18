# Swing Trade Dashboard — website

A standalone FastAPI + server-rendered website version of the swing-trade watchlist
dashboard. This is a separate codebase from the root `dashboard_app.py` Streamlit app —
nothing here imports from it, and the Streamlit app still works exactly as before.

It's decision support only. Nothing here places trades, sizes positions, or gives
personalized financial advice — every recommendation, rating, and strategy idea below is a
transparent, rule-based read of price/technical data, not output from an LLM (there's no
API key wired in), and not real institutional flow data.

## Run it

```bash
cd website
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Then open `http://localhost:8000`. `.env` (for `POLYGON_API_KEY`, `SMTP_*`) is read from the
repo root, so you don't need a second copy.

## Pages

- **Daily Report** (`/daily-report`) - morning brief with conditional swing setups,
  holdings, fundamentals, large price moves, trusted news context and data-date checks.
  A standalone job also generates HTML/PNG/JSON and emails it through QQ or another SMTP
  provider. See [daily email setup](DAILY_REPORT_SETUP.md) for the supplied 8 a.m.
  New York GitHub Actions workflow, free-tier limits and one-time secrets configuration.
- **Candidates** (`/`) — full watchlist scan: score, setup tier (A-watch/B-watch/Developing/
  Avoid), sortable/filterable table, tags, strategy fits, "why it matters" reasons, latest
  news, save-a-scan.
- **Markets** (`/markets`) — daily candlestick charts for BTC, the S&P 500 (SPX), and Nasdaq
  100 (QQQ) side by side, each with EMA20/SMA50/SMA200 and 5D/1M/YTD returns. Edit
  `MARKETS_PAGE_SYMBOLS` in `app/config.py` to change which symbols show here.
- **Market Pulse** (`/market-pulse`) — index context, sector-ETF relative-strength
  leaderboard (a price-based proxy for sector rotation/"smart money" flow — not real
  institutional order-flow or 13F data), today's top-ranked setups, watchlist names sitting
  in leading sectors.
- **Holdings** (`/holdings`) — for symbols you actually own: performance table with a
  **Recommendation** column (Strong Buy / Buy / Hold / Sell-Trim / Strong Sell / Short —
  see below), fundamentals, a full **Position Rating** card with reasons for whichever
  holding you select, Al Brooks price-action read, strategy ideas, and a notes editor that
  persists per symbol.
- **Deep Dive** (`/deep-dive/{symbol}`) — candlestick chart (EMA20/SMA50/SMA200), the full
  indicator set (RSI, MACD, Bollinger, Stochastic, ADX, OBV, relative strength vs SPY,
  pivots, Fibonacci, gap), Al Brooks price-action read, strategy ideas, fundamentals, news,
  thesis notes. Works for any symbol, not just holdings.
- **Watchlist Manager** (`/watchlist`) — add/remove tickers (validated against live price
  data before saving) and manage your holdings list, all persisted immediately. Tag each
  symbol with a sector/theme (Software, Cloud, Semiconductor, Hardware, Manufacturing, …) —
  type any tag, it's remembered for reuse via a suggestion list.
- **Playbook & Notes** (`/playbook`) — free-form dated journal entries, general or tagged to
  a symbol. The place for your own trading experience/observations that don't belong in code.
- **Scan History** (`/scan-history`) — saved scans, a diff between two saved scans (new/
  dropped symbols, score changes), and "forward performance" — pick a past scan and see how
  its picks have actually done since, using live current prices.
- **Paper Trading** (`/paper-trading`) — a fake $500 portfolio that trades itself. See below.

## Position ratings and strategy ideas — what they actually are

**Position Rating** (Holdings page only) turns the same technical signals used everywhere
else in the app — trend vs. 50D/200D, RSI, MACD histogram, Al Brooks always-in read, price
action, relative strength vs SPY — into one label: **Strong Buy, Buy (buy the dip), Hold,
Sell / Trim, Strong Sell,** or **Short (advanced, high risk)**. It's a composite score
(`app/position_rating.py`) mapped onto bands; every rating comes with the specific reasons
that drove it. The "Short" tier only appears for a severe technical breakdown (broken trend +
bearish price action + underperforming the market) and is explicitly flagged as high-risk —
it's a label for what the technicals show, not a suggestion to open a short position.

**Strategy ideas** (Deep Dive and Holdings) map the current setup onto five common trade
*shapes* — Scalp / short-term, Swing call option, Buy shares (long-term hold), LEAP call
(long-dated), Cash-secured put (support level) — each marked as a fit or not, with the
specific reasons why (`app/strategy.py`). This is educational framing, not a recommendation
to place any specific options trade; every strategy carries its own risk (time decay,
assignment, liquidity) this doesn't model.

Both are 100% rule-based — no LLM call. If you later add an `ANTHROPIC_API_KEY`, both modules
are small and self-contained enough to swap the internals for a real model call without
changing any caller.

## Paper Trading — a $500 mock portfolio that trades itself

`/paper-trading` is a fake, local-only portfolio (`app/paper_trading.py`) for testing the
app's own signals against real (paper) outcomes — no real money, no real broker, no real
order ever placed.

- **Starts with $500** and up to **4 concurrent positions**, sized at up to 30% of equity
  each with a 5% cash buffer kept back.
- **Click "Run today's check" once a day.** It's idempotent per calendar day — running it
  again the same day is a no-op until tomorrow (there's a `force` escape hatch used only by
  tests). Every trade executes at that day's close price, since this is meant to run once a
  day, not intraday.
- **Entries**: new positions are picked from your watchlist, ranked by score, among symbols
  currently rated A-watch/B-watch (the same tiers Candidates uses) and not already held.
- **Exits**: a position sells when its Position Rating (the same one shown on Holdings) flips
  to Sell/Trim, Strong Sell, or Short — **but only after it's been held at least 3 days**.
  That's the swing-not-day-trade rule: a rating flip on day one or two doesn't trigger a sale.
  A **hard -8% stop-loss** is the one exception and can fire on day one — that's risk control,
  not a trading-frequency decision.
- **Tracks performance** against the same $500 held in SPY from day one, charted alongside
  the portfolio's own equity curve.
- **Reset portfolio** wipes the simulation back to $500 (trade/equity history is archived
  with a timestamp, not deleted).

This is a decision-support experiment, not a demonstration that any strategy will work with
real money — a 4-symbol, $500 simulation over a short window isn't statistically meaningful.

## Customizing — two places, on purpose

- **Code-level rules**: `app/personal_analysis.py` — `custom_technical_score(snapshot)` /
  `custom_technical_notes(snapshot)`, same hook pattern as the root Streamlit app. Add your
  own discretionary programmatic rules here.
- **No-code journal**: the Playbook & Notes page — dated free-form entries, general or
  per-symbol, for observations and rules that are easier to write in prose than in code.

## Data storage

Everything lives under `website/data/` (separate from the root app's `data/`):

- `watchlist.csv`, `holdings.csv` — symbol, notes, tags (comma-separated). Seeded once from
  the root app's watchlist; edit only through the Watchlist Manager page from then on.
- `scan_history/*.json` — saved scans (`Save current scan` on Candidates, or the
  once-per-day auto-save endpoint).
- `notes/<SYMBOL>.json` — per-symbol thesis/earnings/news notes (Holdings, Deep Dive).
- `notes/playbook.jsonl` — the journal (append-only).
- `paper_trading/portfolio.json`, `trades.jsonl`, `equity.jsonl` — the paper-trading
  simulator's state, trade log, and daily equity snapshots.

## Speed

- A shared `requests.Session` (connection reuse) instead of a fresh connection per Yahoo
  chart request.
- `app/cache.py` is a small in-process TTL cache (price snapshots ~5 min, sector/market
  context ~15 min, fundamentals ~4 hours — sector/PE/beta/market-cap barely move intraday and
  yfinance's unofficial endpoint is the slowest, most rate-limit-prone call in the app). A
  failed/empty fundamentals fetch is **not** cached, so a transient rate-limit doesn't leave a
  symbol looking permanently broken.
- Fundamentals/news for a full watchlist scan are fetched concurrently and the whole batch is
  bounded to ~15 seconds wall-clock (`app/scan.py`) — a handful of slow/throttled symbols
  come back empty for that page load instead of stalling it for minutes. Abandoned calls keep
  running in the background and still warm the cache for the next load.
- "Refresh data" (Candidates page) clears all caches on demand.

**Known limitation**: Yahoo's unofficial fundamentals endpoint (via `yfinance`) does get
rate-limited under heavy use (e.g. hammering "Load fundamentals" across the whole watchlist
repeatedly). When that happens you'll see "N/A"/"Load FA" placeholders that fill in once the
cache warms — this is a characteristic of the free data source, not something the app can
fully avoid.

## Tests

```bash
cd website
pip install -r requirements.txt
pytest -q
```

Covers indicators, price-action patterns, scoring, position ratings, strategy fits, the
paper-trading engine (entries/exits/stop-loss/min-hold-days/reset), storage (watchlist/
holdings/tags/notes/playbook/scan-history persistence), and an API smoke test per route (with
data fetching mocked, so it runs without network access).
