from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

WEBSITE_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = WEBSITE_ROOT.parent

# Reuse the repo-root .env so POLYGON_API_KEY / SMTP_* don't need to be duplicated.
load_dotenv(REPO_ROOT / ".env")

DATA_DIR = WEBSITE_ROOT / "data"
SCAN_HISTORY_DIR = DATA_DIR / "scan_history"
NOTES_DIR = DATA_DIR / "notes"
REPORTS_DIR = WEBSITE_ROOT / "reports"
WATCHLIST_CSV = DATA_DIR / "watchlist.csv"
HOLDINGS_CSV = DATA_DIR / "holdings.csv"
PLAYBOOK_JSONL = NOTES_DIR / "playbook.jsonl"

PAPER_TRADING_DIR = DATA_DIR / "paper_trading"
PAPER_PORTFOLIO_JSON = PAPER_TRADING_DIR / "portfolio.json"
PAPER_TRADES_JSONL = PAPER_TRADING_DIR / "trades.jsonl"
PAPER_EQUITY_JSONL = PAPER_TRADING_DIR / "equity.jsonl"

for path in (DATA_DIR, SCAN_HISTORY_DIR, NOTES_DIR, REPORTS_DIR, PAPER_TRADING_DIR):
    path.mkdir(parents=True, exist_ok=True)

# Paper-trading simulator settings. This is a fake, local-only portfolio for testing the
# app's own signals — no real money, no real broker.
PAPER_STARTING_CASH = 500.0
PAPER_MAX_POSITIONS = 4
PAPER_MAX_POSITION_PCT = 0.30  # up to 30% of current equity in a single new position
PAPER_MIN_CASH_BUFFER_PCT = 0.05  # keep at least 5% of equity uninvested
PAPER_MIN_TRADE_USD = 20.0  # skip a "buy" that would be smaller than this
# "Swing, not day trade": a rating-based sell only fires after a position has been held at
# least this many calendar days. A hard stop-loss can still fire on day one — that's risk
# control, not a trading-frequency decision.
PAPER_MIN_HOLD_DAYS = 3
PAPER_STOP_LOSS_PCT = -8.0
PAPER_ENTRY_SETUPS = {"A-watch", "B-watch"}
PAPER_EXIT_RATINGS = {"Sell / Trim", "Strong Sell", "Short (advanced, high risk)"}

DEFAULT_WATCHLIST = ["SPY", "QQQ", "AAPL"]

DEFAULT_HOLDINGS = ["AAPL"]

# Starting point for the sector/theme tag picker on the Watchlist Manager page. Free-text —
# add more from the UI and they show up here too via storage.all_known_tags().
SUGGESTED_TAGS = [
    "Software",
    "Cloud",
    "Semiconductor",
    "Hardware",
    "Manufacturing",
    "AI",
    "Biotech",
    "Healthcare",
    "Fintech",
    "Energy",
    "Industrials",
    "Aerospace/Defense",
    "Consumer",
    "Retail",
    "Telecom",
    "Crypto",
    "Financials",
    "Real Estate",
]

TICKER_ALIASES = {
    "SPX": "^GSPC",
    "QQQ": "QQQ",
    "BTC": "BTC-USD",
    "ES": "ES=F",
    "SPY": "SPY",
}

# Symbols shown side by side on the Markets page, in this order.
MARKETS_PAGE_SYMBOLS = ["BTC", "SPX", "QQQ"]

# Major sector SPDR ETFs used to approximate sector rotation / "smart money" flow from free
# price data. This is a price-based proxy, not real institutional order-flow or 13F data.
SECTOR_ETFS = {
    "XLK": "Technology",
    "XLF": "Financials",
    "XLE": "Energy",
    "XLV": "Health Care",
    "XLY": "Consumer Discretionary",
    "XLP": "Consumer Staples",
    "XLI": "Industrials",
    "XLB": "Materials",
    "XLRE": "Real Estate",
    "XLU": "Utilities",
    "XLC": "Communication Services",
}
BENCHMARK_SYMBOL = "SPY"

NEWS_LOOKBACK_HOURS = 24
TRUSTED_NEWS_SOURCES = {
    "Reuters",
    "Associated Press",
    "CNBC",
    "MarketWatch",
    "The Wall Street Journal",
    "Barrons",
    "Bloomberg",
    "Financial Times",
    "Investor's Business Daily",
    "Morningstar",
    "PR Newswire",
    "Business Wire",
}

PRICE_SNAPSHOT_TTL_SECONDS = 300
# Sector/PE/beta/market-cap barely move intraday, and yfinance's unofficial endpoint is the
# slowest, most rate-limit-prone call in the app — cache it for hours, not minutes.
FUNDAMENTALS_TTL_SECONDS = 4 * 60 * 60
NEWS_TTL_SECONDS = 900
SECTOR_TTL_SECONDS = 900
MARKET_CONTEXT_TTL_SECONDS = 300
