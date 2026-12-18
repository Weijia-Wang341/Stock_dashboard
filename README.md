# not-financial-advice

A Streamlit dashboard for daily watchlist review. The app screens your symbols for long swing-trade candidates, explains why each one is worth reviewing, and gives you separate views for current holdings, sector comparisons, technical analysis, fundamentals, news, and your own thesis notes.

It is decision support only. It does not place trades, size positions, or make financial decisions for you.

## What changed from the original template

The original `PHASE_A_TASK.md` and `PHASE_B_TASK.md` came from an agentic trading workflow. They are still in the repo for reference, but the dashboard now focuses on a human-reviewed daily report:

- Fast technical scan first, using concurrent Yahoo chart requests.
- Fundamentals and news are optional in the main scan because those network calls are much slower.
- New long swing score that looks beyond moving averages/RSI: trend alignment, relative volume, ATR, breakout proximity, pullback-to-EMA20 quality, MACD histogram, and Al Brooks-inspired price-action notes.
- Native Streamlit pages for the main dashboard, holdings FA review, and swing-rule backtesting.
- Holdings FA page for AAPL, including performance, fundamental snapshot, news, technical read, and your own longer-term notes.
- Deep dive page for technical + fundamental review, recent news, and manual earnings/news notes.

## Pages

- `dashboard_app.py` / main page: daily watchlist candidates, holdings/sector quick view, and single-symbol deep dive.
- `Holdings FA`: focused review page for your current holdings and longer-term FA notes.
- `Backtesting`: simple historical rule test for the long swing setup.
- `Scan History`: saved dashboard scans from `data/scan_history/`.

The backtest enters on the next open after a setup signal, then exits by ATR stop, ATR target, losing the SMA20, or max holding days. Treat this as a rule-comparison tool, not proof that a strategy will work live.

## Saved History

Streamlit cache is temporary. It makes refreshes faster, but it is not a research log.

Use the `Save current scan` button on the main dashboard to save a JSON snapshot under:

```text
data/scan_history/
```

Use the `Scan History` page to review previous saved scans.

## Personal Technical Analysis

Edit `personal_analysis.py` to add your own price-action rules. The dashboard imports:

- `custom_technical_score(snapshot)` for extra scoring points.
- `custom_technical_notes(snapshot)` for custom notes shown in candidate and deep-dive explanations.

This is the intended place to add your own Al Brooks study notes, journal observations, and discretionary pattern checks over time.

## Put/Call Ratio

The first-page table has a `put_call_ratio` column. For now it reads from:

```text
data/put_call_ratios.csv
```

Reliable symbol-level put/call ratios usually require an options data provider or computing the ratio from full option-chain put/call volume. Cboe publishes market-wide volume and put/call ratio statistics, while detailed single-name options analytics usually come from paid feeds such as Cboe DataShop, Nasdaq options data products, Polygon options data, ORATS, Tradier, or Intrinio.

## News Analysis

News uses Polygon when `POLYGON_API_KEY` is set. The app now requests articles from the last 24 hours, filters to a curated reliable-source list, and summarizes catalysts such as earnings, guidance, analyst actions, macro/Fed, regulation, legal risk, AI/cloud, and deal activity.

Edit these constants in `dashboard_app.py` to tune the news behavior:

- `NEWS_LOOKBACK_HOURS`
- `TRUSTED_NEWS_SOURCES`

## Run locally

```bash
streamlit run dashboard_app.py
```

If Streamlit is only installed inside the included virtualenv, use:

```bash
./.venv313/bin/streamlit run dashboard_app.py
```

## Data sources

- Prices: Yahoo Finance chart endpoint.
- Fundamentals: `yfinance`, loaded on demand.
- News: Polygon, only when `POLYGON_API_KEY` is set.

Create a `.env` file if you want Polygon headlines:

```bash
POLYGON_API_KEY=your_key_here
```

## Watchlist

Edit `watchlist.csv` to change the scan universe. The dashboard also includes a separate editable holdings field with the current defaults:

```text
AAPL
```

## Tests

```bash
./.venv313/bin/python -m pytest -q
```
