from __future__ import annotations

import json
import math
import os
import smtplib
import ssl
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.message import EmailMessage
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
import yfinance as yf
from dotenv import load_dotenv

try:
    from personal_analysis import custom_technical_notes, custom_technical_score
except Exception:
    custom_technical_notes = None
    custom_technical_score = None

load_dotenv()

ROOT = Path(__file__).resolve().parent
REPORTS_DIR = ROOT / "reports"
REPORTS_DIR.mkdir(exist_ok=True)
DATA_DIR = ROOT / "data"
SCAN_HISTORY_DIR = DATA_DIR / "scan_history"
SCAN_HISTORY_DIR.mkdir(exist_ok=True, parents=True)

DEFAULT_WATCHLIST = ["SPY", "QQQ", "AAPL"]

CURRENT_HOLDINGS = ["AAPL"]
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

TICKER_ALIASES = {
    "SPX": "^GSPC",
    "QQQ": "QQQ",
    "BTC": "BTC-USD",
    "ES": "ES=F",
    "SPY": "SPY",
}


def fetch_json(url: str, timeout: int = 20) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/537.36",
            "Accept": "application/json,text/plain,*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def value_at(values: Any, index: int) -> float | None:
    if not values or index >= len(values):
        return None
    value = values[index]
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def is_valid_number(value: Any) -> bool:
    return isinstance(value, (int, float, np.integer, np.floating)) and not pd.isna(value)


@lru_cache(maxsize=256)
def get_price_snapshot(symbol: str) -> dict[str, Any]:
    ticker = get_ticker_for_symbol(symbol)
    hist = download_history(ticker)
    if hist.empty:
        return {}

    latest = hist.iloc[-1]
    prev = hist.iloc[-2] if len(hist) > 1 else hist.iloc[-1]
    open_price = float(latest.get("open", np.nan))
    close_price = float(latest.get("close", np.nan))
    prev_close = float(prev.get("close", np.nan))
    high_price = float(latest.get("high", np.nan))
    low_price = float(latest.get("low", np.nan))
    volume = float(latest.get("volume", np.nan))

    change_pct = ((close_price / prev_close) - 1.0) * 100 if prev_close else np.nan

    sma20 = float(hist["close"].rolling(20).mean().iloc[-1]) if not hist["close"].empty else np.nan
    sma50 = float(hist["close"].rolling(50).mean().iloc[-1]) if not hist["close"].empty else np.nan
    sma200 = float(hist["close"].rolling(200).mean().iloc[-1]) if not hist["close"].empty else np.nan

    rsi = compute_rsi(hist["close"])
    macd, signal, histo = compute_macd(hist["close"])
    atr = compute_atr(hist)
    avg_volume_20 = hist["volume"].rolling(20).mean()
    high_20 = hist["high"].rolling(20).max()
    low_20 = hist["low"].rolling(20).min()
    high_50 = hist["high"].rolling(50).max()
    ema20 = hist["close"].ewm(span=20, adjust=False).mean()

    latest_rsi = float(rsi.iloc[-1]) if not rsi.empty else np.nan
    latest_macd = float(macd.iloc[-1]) if not macd.empty else np.nan
    latest_signal = float(signal.iloc[-1]) if not signal.empty else np.nan
    latest_hist = float(histo.iloc[-1]) if not histo.empty else np.nan
    latest_atr = float(atr.iloc[-1]) if not atr.empty else np.nan
    latest_avg_volume_20 = float(avg_volume_20.iloc[-1]) if not avg_volume_20.empty else np.nan
    relative_volume = volume / latest_avg_volume_20 if latest_avg_volume_20 else np.nan
    latest_high_20 = float(high_20.iloc[-1]) if not high_20.empty else np.nan
    latest_low_20 = float(low_20.iloc[-1]) if not low_20.empty else np.nan
    latest_high_50 = float(high_50.iloc[-1]) if not high_50.empty else np.nan
    latest_ema20 = float(ema20.iloc[-1]) if not ema20.empty else np.nan
    distance_to_20d_high = ((latest_high_20 / close_price) - 1.0) * 100 if close_price else np.nan
    pullback_to_ema20_pct = ((close_price / latest_ema20) - 1.0) * 100 if latest_ema20 else np.nan
    atr_pct = (latest_atr / close_price) * 100 if close_price else np.nan
    price_action = analyze_price_action(hist)

    return {
        "symbol": symbol,
        "ticker": ticker,
        "open": open_price,
        "close": close_price,
        "high": high_price,
        "low": low_price,
        "prev_close": prev_close,
        "change_pct": change_pct,
        "volume": volume,
        "sma20": sma20,
        "sma50": sma50,
        "sma200": sma200,
        "rsi14": latest_rsi,
        "macd": latest_macd,
        "signal": latest_signal,
        "macd_hist": latest_hist,
        "atr14": latest_atr,
        "atr_pct": atr_pct,
        "avg_volume_20": latest_avg_volume_20,
        "relative_volume": relative_volume,
        "ema20": latest_ema20,
        "high_20": latest_high_20,
        "low_20": latest_low_20,
        "high_50": latest_high_50,
        "distance_to_20d_high": distance_to_20d_high,
        "pullback_to_ema20_pct": pullback_to_ema20_pct,
        "return_5d": compute_return_pct(hist["close"], 5),
        "return_20d": compute_return_pct(hist["close"], 20),
        "return_60d": compute_return_pct(hist["close"], 60),
        "return_ytd": compute_ytd_return_pct(hist["close"]),
        "price_action": price_action,
        "history": hist,
    }


@lru_cache(maxsize=256)
def download_history(ticker: str) -> pd.DataFrame:
    quoted = urllib.parse.quote(ticker, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quoted}?range=2y&interval=1d"
    try:
        payload = fetch_json(url, timeout=20)
    except Exception:
        return pd.DataFrame()

    chart = payload.get("chart", {})
    if chart.get("error"):
        return pd.DataFrame()

    result = chart.get("result") or []
    if not result:
        return pd.DataFrame()

    raw = result[0]
    timestamps = raw.get("timestamp") or []
    quote = (raw.get("indicators", {}).get("quote") or [{}])[0]

    bars = []
    for index, ts in enumerate(timestamps):
        row = {
            "date": datetime.fromtimestamp(ts).strftime("%Y-%m-%d"),
            "open": value_at(quote.get("open"), index),
            "high": value_at(quote.get("high"), index),
            "low": value_at(quote.get("low"), index),
            "close": value_at(quote.get("close"), index),
            "volume": value_at(quote.get("volume"), index),
        }
        if all(row[key] is not None for key in ("open", "high", "low", "close")):
            bars.append(row)

    if not bars:
        return pd.DataFrame()

    hist = pd.DataFrame(bars)
    hist["date"] = pd.to_datetime(hist["date"])
    hist = hist.set_index("date").sort_index()
    hist = hist[["open", "high", "low", "close", "volume"]].copy()
    return hist


@st.cache_data(ttl=900)
def fetch_fundamentals(symbol: str) -> dict[str, Any]:
    ticker = get_ticker_for_symbol(symbol)
    try:
        stock = yf.Ticker(ticker)
        info = stock.info or {}
    except Exception:
        info = {}

    return {
        "sector": info.get("sector") or "N/A",
        "industry": info.get("industry") or "N/A",
        "market_cap": info.get("marketCap") or np.nan,
        "beta": info.get("beta") or np.nan,
        "pe": info.get("trailingPE") or np.nan,
        "dividend_yield": info.get("dividendYield") or np.nan,
        "earnings_date": normalize_dates(info.get("earningsDate")),
        "fifty_two_week_high": info.get("fiftyTwoWeekHigh") or np.nan,
        "fifty_two_week_low": info.get("fiftyTwoWeekLow") or np.nan,
    }


@st.cache_data(ttl=900)
def fetch_news(symbol: str) -> list[dict[str, str]]:
    api_key = os.getenv("POLYGON_API_KEY", "").strip()
    if not api_key:
        return []
    ticker = get_ticker_for_symbol(symbol)
    try:
        since = pd.Timestamp.utcnow() - pd.Timedelta(hours=NEWS_LOOKBACK_HOURS)
        params = urllib.parse.urlencode(
            {
                "ticker": ticker,
                "limit": 10,
                "order": "desc",
                "sort": "published_utc",
                "published_utc.gte": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "apiKey": api_key,
            }
        )
        url = f"https://api.polygon.io/v2/reference/news?{params}"
        resp = requests.get(url, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        results = []
        for item in data.get("results", []):
            publisher = (item.get("publisher") or {}).get("name", "") or ""
            if publisher and publisher not in TRUSTED_NEWS_SOURCES:
                continue
            results.append(
                {
                    "title": item.get("title", "") or "",
                    "description": item.get("description", "") or "",
                    "url": item.get("article_url") or item.get("url") or "",
                    "publisher": publisher,
                    "published_utc": item.get("published_utc", "") or "",
                    "tickers": item.get("tickers") or [],
                    "insights": item.get("insights") or [],
                }
            )
        return results[:5]
    except Exception:
        return []


@st.cache_data(ttl=900)
def get_market_context() -> dict[str, Any]:
    context = {}
    for symbol in ["^GSPC", "ES=F", "BTC-USD"]:
        snap = get_price_snapshot(symbol)
        if snap:
            context[symbol] = {
                "close": snap.get("close"),
                "change_pct": snap.get("change_pct"),
                "volume": snap.get("volume"),
            }
    return context


@st.cache_data(ttl=900)
def build_watchlist_scan(watchlist: list[str], include_fundamentals: bool = False, include_news: bool = False) -> list[dict[str, Any]]:
    rows = []
    unique_symbols = list(dict.fromkeys(symbol.strip().upper() for symbol in watchlist if symbol.strip()))

    snapshots: dict[str, dict[str, Any]] = {}
    max_workers = min(10, max(1, len(unique_symbols)))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(get_price_snapshot, symbol): symbol for symbol in unique_symbols}
        for future in as_completed(futures):
            symbol = futures[future]
            try:
                snapshots[symbol] = future.result()
            except Exception:
                snapshots[symbol] = {}

    for symbol in unique_symbols:
        snap = snapshots.get(symbol, {})
        if not snap:
            continue
        fundamentals = fetch_fundamentals(symbol) if include_fundamentals else {}
        news = fetch_news(symbol) if include_news else []
        score, reasons, setup = score_swing_candidate(snap, fundamentals, news)

        rows.append(make_scan_row(symbol, snap, fundamentals, news, score, reasons, setup))

    return sorted(rows, key=lambda r: (-r["score"], -float(r.get("relative_volume") or 0), -float(r.get("return_20d") or 0)))


def compute_rsi(series: pd.Series, window: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(window=window, min_periods=window).mean()
    avg_loss = loss.rolling(window=window, min_periods=window).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50)


def compute_atr(hist: pd.DataFrame, window: int = 14) -> pd.Series:
    high_low = hist["high"] - hist["low"]
    high_close = (hist["high"] - hist["close"].shift()).abs()
    low_close = (hist["low"] - hist["close"].shift()).abs()
    true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return true_range.rolling(window=window, min_periods=window).mean()


def compute_return_pct(series: pd.Series, periods: int) -> float:
    if len(series) <= periods:
        return np.nan
    start = float(series.iloc[-periods - 1])
    end = float(series.iloc[-1])
    return ((end / start) - 1.0) * 100 if start else np.nan


def compute_ytd_return_pct(series: pd.Series) -> float:
    if series.empty:
        return np.nan
    current_year = series.index[-1].year
    ytd = series[series.index.year == current_year]
    if len(ytd) < 2:
        return np.nan
    start = float(ytd.iloc[0])
    end = float(ytd.iloc[-1])
    return ((end / start) - 1.0) * 100 if start else np.nan


def compute_macd(series: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    ema12 = series.ewm(span=12, adjust=False).mean()
    ema26 = series.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    histo = macd - signal
    return macd, signal, histo


def analyze_price_action(hist: pd.DataFrame) -> dict[str, Any]:
    if len(hist) < 25:
        return {"notes": ["not enough bars for price-action read"], "bull_score": 0, "bear_score": 0}

    recent = hist.tail(6).copy()
    latest = recent.iloc[-1]
    previous = recent.iloc[-2]
    body = abs(float(latest["close"] - latest["open"]))
    bar_range = float(latest["high"] - latest["low"])
    close_location = (latest["close"] - latest["low"]) / bar_range if bar_range else 0.5
    upper_tail = float(latest["high"] - max(latest["open"], latest["close"]))
    lower_tail = float(min(latest["open"], latest["close"]) - latest["low"])
    bull_bars = int((recent["close"] > recent["open"]).sum())
    consecutive_bull = 0
    for _, row in recent.iloc[::-1].iterrows():
        if row["close"] > row["open"]:
            consecutive_bull += 1
        else:
            break

    notes = []
    bull_score = 0
    bear_score = 0

    if latest["close"] > latest["open"] and close_location >= 0.65 and body >= bar_range * 0.45:
        bull_score += 2
        notes.append("strong bull close near the high")
    if consecutive_bull >= 2:
        bull_score += 1
        notes.append(f"{consecutive_bull} consecutive bull bars")
    if latest["high"] > hist["high"].iloc[-21:-1].max() and close_location >= 0.6:
        bull_score += 2
        notes.append("breakout above the prior 20-bar high")
    if latest["low"] > previous["low"] and latest["high"] > previous["high"]:
        bull_score += 1
        notes.append("higher high and higher low")
    if latest["high"] <= previous["high"] and latest["low"] >= previous["low"]:
        notes.append("inside bar, likely pause or breakout-mode bar")
    if latest["high"] >= previous["high"] and latest["low"] <= previous["low"]:
        notes.append("outside bar, expect more two-sided trading")
    if latest["close"] < latest["open"] and close_location <= 0.35 and body >= bar_range * 0.45:
        bear_score += 2
        notes.append("strong bear close near the low")
    if upper_tail > body and close_location < 0.55:
        bear_score += 1
        notes.append("upper tail shows sellers above")
    if lower_tail > body and close_location > 0.45:
        bull_score += 1
        notes.append("lower tail shows buyers below")
    if bull_bars >= 4:
        bull_score += 1
        notes.append("buyers controlled most recent bars")

    return {
        "notes": notes or ["neutral bar, no clear price-action edge"],
        "bull_score": bull_score,
        "bear_score": bear_score,
        "close_location": close_location,
    }


def score_swing_candidate(snap: dict[str, Any], fundamentals: dict[str, Any], news: list[dict[str, str]]) -> tuple[int, list[str], str]:
    score = 0
    reasons = []

    if snap.get("close", 0) > snap.get("sma20", np.inf) > 0:
        score += 1
        reasons.append("price above 20D trend")
    if snap.get("sma20", 0) > snap.get("sma50", np.inf) > 0 and snap.get("close", 0) > snap.get("sma50", 0):
        score += 2
        reasons.append("20D above 50D with price holding trend")
    if snap.get("close", 0) > snap.get("sma200", np.inf) > 0:
        score += 1
        reasons.append("above 200D long-term trend")
    if is_valid_number(snap.get("rsi14")) and 50 <= snap["rsi14"] <= 70:
        score += 1
        reasons.append("RSI supports momentum without looking stretched")
    if is_valid_number(snap.get("relative_volume")) and snap["relative_volume"] >= 1.25:
        score += 1
        reasons.append("volume above 20D average")
    if is_valid_number(snap.get("distance_to_20d_high")) and snap["distance_to_20d_high"] <= 3:
        score += 1
        reasons.append("near a 20D breakout area")
    if is_valid_number(snap.get("pullback_to_ema20_pct")) and -2.5 <= snap["pullback_to_ema20_pct"] <= 4:
        score += 1
        reasons.append("close is near the 20D EMA, useful for pullback review")
    if is_valid_number(snap.get("macd_hist")) and snap["macd_hist"] > 0:
        score += 1
        reasons.append("MACD histogram is positive")

    price_action = snap.get("price_action", {})
    score += int(price_action.get("bull_score", 0))
    if price_action.get("bull_score", 0) > price_action.get("bear_score", 0):
        reasons.extend(price_action.get("notes", [])[:2])
    elif price_action.get("bear_score", 0) > 0:
        reasons.append("price action has caution flags: " + "; ".join(price_action.get("notes", [])[:2]))

    if news:
        score += 1
        reasons.append("fresh news available for catalyst review")
    if fundamentals.get("earnings_date"):
        reasons.append("earnings date needs event-risk check")

    if custom_technical_score:
        try:
            score += int(custom_technical_score(snap))
        except Exception:
            pass
    if custom_technical_notes:
        try:
            reasons.extend(custom_technical_notes(snap)[:3])
        except Exception:
            pass

    if score >= 9:
        setup = "A-watch"
    elif score >= 6:
        setup = "B-watch"
    elif score >= 4:
        setup = "Developing"
    else:
        setup = "Avoid/Wait"

    return score, reasons, setup


def make_scan_row(
    symbol: str,
    snap: dict[str, Any],
    fundamentals: dict[str, Any],
    news: list[dict[str, str]],
    score: int,
    reasons: list[str],
    setup: str,
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "ticker": snap.get("ticker"),
        "close": snap.get("close"),
        "change_pct": snap.get("change_pct"),
        "volume": snap.get("volume"),
        "relative_volume": snap.get("relative_volume"),
        "rsi14": snap.get("rsi14"),
        "sma20": snap.get("sma20"),
        "sma50": snap.get("sma50"),
        "sma200": snap.get("sma200"),
        "ema20": snap.get("ema20"),
        "atr_pct": snap.get("atr_pct"),
        "return_5d": snap.get("return_5d"),
        "return_20d": snap.get("return_20d"),
        "return_60d": snap.get("return_60d"),
        "return_ytd": snap.get("return_ytd"),
        "distance_to_20d_high": snap.get("distance_to_20d_high"),
        "pullback_to_ema20_pct": snap.get("pullback_to_ema20_pct"),
        "price_action": "; ".join(snap.get("price_action", {}).get("notes", [])),
        "put_call_ratio": get_put_call_ratio(symbol),
        "news_summary": summarize_news(news),
        "score": score,
        "setup": setup,
        "reasons": reasons,
        "sector": fundamentals.get("sector", "Load FA"),
        "industry": fundamentals.get("industry", "Load FA"),
        "market_cap": fundamentals.get("market_cap", np.nan),
        "pe": fundamentals.get("pe", np.nan),
        "beta": fundamentals.get("beta", np.nan),
        "earnings_date": fundamentals.get("earnings_date"),
        "news": news,
        "high_52w": fundamentals.get("fifty_two_week_high"),
        "low_52w": fundamentals.get("fifty_two_week_low"),
    }


def summarize_news(news: list[dict[str, Any]]) -> str:
    if not news:
        return "No trusted 24h news"

    catalyst_terms = {
        "earnings": "earnings",
        "guidance": "guidance",
        "analyst": "analyst action",
        "upgrade": "upgrade",
        "downgrade": "downgrade",
        "revenue": "revenue",
        "margin": "margin",
        "ai": "AI",
        "cloud": "cloud",
        "regulatory": "regulatory",
        "lawsuit": "legal",
        "deal": "deal/M&A",
        "partnership": "partnership",
        "fed": "macro/Fed",
        "inflation": "macro/inflation",
    }
    text = " ".join(f"{item.get('title', '')} {item.get('description', '')}" for item in news).lower()
    found = [label for term, label in catalyst_terms.items() if term in text]

    sentiment = []
    for item in news:
        for insight in item.get("insights", []) or []:
            value = insight.get("sentiment")
            if value:
                sentiment.append(str(value))

    parts = []
    if found:
        parts.append("topics: " + ", ".join(dict.fromkeys(found)))
    if sentiment:
        counts = pd.Series(sentiment).value_counts().to_dict()
        parts.append("sentiment: " + ", ".join(f"{key} {value}" for key, value in counts.items()))
    publishers = [item.get("publisher") for item in news if item.get("publisher")]
    if publishers:
        parts.append("sources: " + ", ".join(dict.fromkeys(publishers[:3])))
    return " | ".join(parts) if parts else f"{len(news)} trusted 24h headlines"


def load_put_call_ratios(path: Path | None = None) -> dict[str, float]:
    source = path or DATA_DIR / "put_call_ratios.csv"
    if not source.exists():
        return {}
    try:
        df = pd.read_csv(source)
    except Exception:
        return {}
    required = {"symbol", "put_call_ratio"}
    if not required.issubset(set(df.columns)):
        return {}
    ratios: dict[str, float] = {}
    for _, row in df.iterrows():
        symbol = str(row["symbol"]).strip().upper()
        value = row["put_call_ratio"]
        if symbol and is_valid_number(value):
            ratios[symbol] = float(value)
    return ratios


def get_put_call_ratio(symbol: str) -> float:
    ratios = load_put_call_ratios()
    return ratios.get(symbol.strip().upper(), np.nan)


def serialize_scan_rows(scan_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    serializable = []
    for row in scan_rows:
        item = {}
        for key, value in row.items():
            if isinstance(value, pd.DataFrame):
                continue
            if isinstance(value, (np.integer, np.floating)):
                value = float(value)
            if isinstance(value, float) and np.isnan(value):
                value = None
            item[key] = value
        serializable.append(item)
    return serializable


def save_scan_history(scan_rows: list[dict[str, Any]], label: str = "dashboard") -> Path:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    path = SCAN_HISTORY_DIR / f"{label}_{ts}.json"
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "label": label,
        "items": serialize_scan_rows(scan_rows),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def list_scan_history() -> list[Path]:
    if not SCAN_HISTORY_DIR.exists():
        return []
    return sorted(SCAN_HISTORY_DIR.glob("*.json"), reverse=True)


def load_scan_history(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def build_fundamental_rows(symbols: list[str]) -> list[dict[str, Any]]:
    rows = []
    for symbol in symbols:
        snap = get_price_snapshot(symbol)
        fundamentals = fetch_fundamentals(symbol)
        news = fetch_news(symbol)
        score, reasons, setup = score_swing_candidate(snap, fundamentals, news)
        rows.append(
            {
                "symbol": symbol,
                "setup": setup,
                "score": score,
                "sector": fundamentals.get("sector"),
                "industry": fundamentals.get("industry"),
                "market_cap": fundamentals.get("market_cap"),
                "trailing_pe": fundamentals.get("pe"),
                "beta": fundamentals.get("beta"),
                "earnings_date": fundamentals.get("earnings_date") or "n/a",
                "news_count": len(news),
                "technical_read": "; ".join(reasons[:3]) if reasons else "No strong technical signal",
            }
        )
    return rows


def normalize_dates(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, list) and value:
        value = value[0]
    if isinstance(value, (int, float)):
        try:
            return pd.to_datetime(value, unit="s").strftime("%Y-%m-%d")
        except Exception:
            return None
    if isinstance(value, str):
        try:
            return pd.to_datetime(value).strftime("%Y-%m-%d")
        except Exception:
            return None
    return str(value)


def get_ticker_for_symbol(symbol: str) -> str:
    symbol = symbol.strip().upper()
    return TICKER_ALIASES.get(symbol, symbol)


def format_currency(value: Any) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "n/a"
    return f"${value:,.0f}"


def format_pct(value: Any) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "n/a"
    return f"{value:.2f}%"


def format_number(value: Any, digits: int = 2) -> str:
    if value is None or not is_valid_number(value):
        return "n/a"
    return f"{float(value):,.{digits}f}"


def load_watchlist(path: str | None = None) -> list[str]:
    if path and os.path.exists(path):
        try:
            df = pd.read_csv(path)
            items = [str(x).strip().upper() for x in df["symbol"].dropna().tolist() if str(x).strip()]
            return items or DEFAULT_WATCHLIST
        except Exception:
            pass
    return DEFAULT_WATCHLIST


def build_performance_rows(symbols: list[str]) -> list[dict[str, Any]]:
    rows = []
    for symbol in symbols:
        snap = get_price_snapshot(symbol)
        if not snap:
            rows.append({"symbol": symbol, "status": "no data"})
            continue
        rows.append(
            {
                "symbol": symbol,
                "close": snap.get("close"),
                "1D": snap.get("change_pct"),
                "5D": snap.get("return_5d"),
                "1M": snap.get("return_20d"),
                "3M": snap.get("return_60d"),
                "YTD": snap.get("return_ytd"),
                "trend": "Bull" if snap.get("close", 0) > snap.get("sma50", np.inf) else "Below 50D",
                "price_action": "; ".join(snap.get("price_action", {}).get("notes", [])[:2]),
            }
        )
    return rows


def prepare_backtest_frame(symbol: str) -> pd.DataFrame:
    hist = download_history(get_ticker_for_symbol(symbol))
    if hist.empty:
        return hist
    df = hist.copy()
    df["sma20"] = df["close"].rolling(20).mean()
    df["sma50"] = df["close"].rolling(50).mean()
    df["sma200"] = df["close"].rolling(200).mean()
    df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
    df["rsi14"] = compute_rsi(df["close"])
    df["atr14"] = compute_atr(df)
    df["avg_volume_20"] = df["volume"].rolling(20).mean()
    df["relative_volume"] = df["volume"] / df["avg_volume_20"]
    df["high_20"] = df["high"].rolling(20).max()
    df["distance_to_20d_high"] = ((df["high_20"] / df["close"]) - 1.0) * 100
    df["pullback_to_ema20_pct"] = ((df["close"] / df["ema20"]) - 1.0) * 100
    return df.dropna()


def run_swing_backtest(
    symbol: str,
    initial_cash: float = 10_000.0,
    max_hold_days: int = 20,
    stop_atr: float = 2.0,
    target_atr: float = 3.0,
    min_rsi: float = 50.0,
    max_rsi: float = 70.0,
    min_relative_volume: float = 1.0,
    max_breakout_distance_pct: float = 5.0,
) -> dict[str, Any]:
    df = prepare_backtest_frame(symbol)
    if len(df) < 30:
        return {"symbol": symbol, "trades": [], "equity": pd.DataFrame(), "summary": {"error": "not enough history"}}

    cash = initial_cash
    position: dict[str, Any] | None = None
    trades = []
    equity_rows = []

    for index in range(len(df) - 1):
        date = df.index[index]
        row = df.iloc[index]
        next_row = df.iloc[index + 1]

        if position:
            hold_days = index - position["entry_index"]
            stop_price = position["entry_price"] - (position["atr"] * stop_atr)
            target_price = position["entry_price"] + (position["atr"] * target_atr)
            exit_price = None
            exit_reason = None

            if row["low"] <= stop_price:
                exit_price = stop_price
                exit_reason = "ATR stop"
            elif row["high"] >= target_price:
                exit_price = target_price
                exit_reason = "ATR target"
            elif row["close"] < row["sma20"]:
                exit_price = row["close"]
                exit_reason = "lost SMA20"
            elif hold_days >= max_hold_days:
                exit_price = row["close"]
                exit_reason = "max hold"

            if exit_price is not None:
                cash = position["shares"] * exit_price
                trades.append(
                    {
                        "entry_date": position["entry_date"].strftime("%Y-%m-%d"),
                        "exit_date": date.strftime("%Y-%m-%d"),
                        "entry_price": position["entry_price"],
                        "exit_price": exit_price,
                        "return_pct": ((exit_price / position["entry_price"]) - 1.0) * 100,
                        "hold_days": hold_days,
                        "exit_reason": exit_reason,
                    }
                )
                position = None

        if not position:
            signal = (
                row["close"] > row["sma50"] > row["sma200"]
                and min_rsi <= row["rsi14"] <= max_rsi
                and row["relative_volume"] >= min_relative_volume
                and row["distance_to_20d_high"] <= max_breakout_distance_pct
                and -3 <= row["pullback_to_ema20_pct"] <= 6
            )
            if signal and next_row["open"] > 0:
                entry_price = float(next_row["open"])
                position = {
                    "entry_index": index + 1,
                    "entry_date": df.index[index + 1],
                    "entry_price": entry_price,
                    "shares": cash / entry_price,
                    "atr": float(row["atr14"]),
                }

        equity = cash if not position else position["shares"] * row["close"]
        equity_rows.append({"date": date, "equity": equity})

    if position:
        final_row = df.iloc[-1]
        cash = position["shares"] * final_row["close"]
        trades.append(
            {
                "entry_date": position["entry_date"].strftime("%Y-%m-%d"),
                "exit_date": df.index[-1].strftime("%Y-%m-%d"),
                "entry_price": position["entry_price"],
                "exit_price": float(final_row["close"]),
                "return_pct": ((float(final_row["close"]) / position["entry_price"]) - 1.0) * 100,
                "hold_days": len(df) - 1 - position["entry_index"],
                "exit_reason": "end of data",
            }
        )

    equity_df = pd.DataFrame(equity_rows).set_index("date") if equity_rows else pd.DataFrame()
    final_equity = cash
    buy_hold_return = ((df["close"].iloc[-1] / df["close"].iloc[0]) - 1.0) * 100
    returns = [trade["return_pct"] for trade in trades]
    wins = [ret for ret in returns if ret > 0]
    max_drawdown = 0.0
    if not equity_df.empty:
        peak = equity_df["equity"].cummax()
        drawdown = (equity_df["equity"] / peak - 1.0) * 100
        max_drawdown = float(drawdown.min())

    summary = {
        "ending_equity": final_equity,
        "total_return_pct": ((final_equity / initial_cash) - 1.0) * 100,
        "buy_hold_return_pct": buy_hold_return,
        "trades": len(trades),
        "win_rate_pct": (len(wins) / len(trades) * 100) if trades else np.nan,
        "avg_trade_return_pct": float(np.mean(returns)) if returns else np.nan,
        "max_drawdown_pct": max_drawdown,
    }
    return {"symbol": symbol, "trades": trades, "equity": equity_df, "summary": summary}


def export_report(scan_rows: list[dict[str, Any]], mode: str, output_dir: str | None = None) -> Path:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    report_path = Path(output_dir or REPORTS_DIR) / f"{mode}_{ts}.json"
    report_path.parent.mkdir(exist_ok=True, parents=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "items": scan_rows,
    }
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return report_path


def export_html_report(scan_rows: list[dict[str, Any]], mode: str, output_dir: str | None = None) -> Path:
    html_path = (Path(output_dir or REPORTS_DIR) / f"{mode}_report.html").resolve()
    html_path.parent.mkdir(exist_ok=True, parents=True)

    rows_html = ""
    for item in scan_rows:
        reasons = escape(" | ".join(item.get("reasons", [])))
        rows_html += (
            f"<tr><td>{escape(str(item['symbol']))}</td>"
            f"<td>{format_pct(item.get('change_pct'))}</td>"
            f"<td>{format_number(item.get('rsi14'), 1)}</td>"
            f"<td>{escape(str(item.get('setup', 'n/a')))}</td>"
            f"<td>{reasons}</td></tr>"
        )

    html = f"""
    <html><body>
      <h1>Daily Watchlist Report</h1>
      <p>Mode: {mode}</p>
      <p>Generated at: {datetime.now(timezone.utc).isoformat()}</p>
      <table>
        <tr><th>Symbol</th><th>Change</th><th>RSI</th><th>Setup</th><th>Why it matters</th></tr>
        {rows_html}
      </table>
    </body></html>
    """
    html_path.write_text(html, encoding="utf-8")
    return html_path


def send_email(report_path: Path, email_address: str, mode: str) -> bool:
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USERNAME", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    smtp_from = os.getenv("SMTP_FROM", smtp_user).strip()
    if not all([smtp_host, smtp_user, smtp_password, email_address]):
        return False

    msg = EmailMessage()
    msg["Subject"] = f"Daily Watchlist Report ({mode})"
    msg["From"] = smtp_from
    msg["To"] = email_address
    msg.set_content(f"Daily watchlist report attached from {report_path.name}")

    with report_path.open("rb") as fh:
        msg.add_attachment(fh.read(), maintype="application", subtype="json", filename=report_path.name)

    context = ssl.create_default_context()
    with smtplib.SMTP(smtp_host, smtp_port) as smtp:
        smtp.starttls(context=context)
        smtp.login(smtp_user, smtp_password)
        smtp.send_message(msg)
    return True


def generate_daily_report(mode: str = "morning", watchlist_path: str | None = None, output_dir: str | None = None, email_address: str | None = None) -> dict[str, Any]:
    watchlist = load_watchlist(watchlist_path)
    scan_rows = build_watchlist_scan(watchlist)
    report_json = export_report(scan_rows, mode, output_dir)
    export_html_report(scan_rows, mode, output_dir)

    if email_address:
        send_email(report_json, email_address, mode)

    return {"report_path": str(report_json), "rows": scan_rows}


def render_market_context() -> None:
    context = get_market_context()
    col1, col2, col3 = st.columns(3)
    if "^GSPC" in context and context["^GSPC"].get("close"):
        col1.metric("S&P 500", f"{context['^GSPC']['close']:.2f}", f"{context['^GSPC']['change_pct']:.2f}%")
    if "ES=F" in context and context["ES=F"].get("close"):
        col2.metric("ES Mini", f"{context['ES=F']['close']:.2f}", f"{context['ES=F']['change_pct']:.2f}%")
    if "BTC-USD" in context and context["BTC-USD"].get("close"):
        col3.metric("BTC", f"{context['BTC-USD']['close']:.2f}", f"{context['BTC-USD']['change_pct']:.2f}%")


def render_price_chart(symbol: str) -> None:
    snap = get_price_snapshot(symbol)
    history = snap.get("history", pd.DataFrame())
    if history.empty:
        st.warning("No price history available for this symbol.")
        return

    fig = go.Figure()
    fig.add_trace(
        go.Candlestick(
            x=history.index,
            open=history["open"],
            high=history["high"],
            low=history["low"],
            close=history["close"],
            name="Price",
        )
    )
    fig.add_trace(go.Scatter(x=history.index, y=history["close"].ewm(span=20, adjust=False).mean(), mode="lines", name="EMA20", line=dict(color="#f59e0b", width=1)))
    fig.add_trace(go.Scatter(x=history.index, y=history["close"].rolling(50).mean(), mode="lines", name="SMA50", line=dict(color="#0ea5e9", width=1)))
    fig.add_trace(go.Scatter(x=history.index, y=history["close"].rolling(200).mean(), mode="lines", name="SMA200", line=dict(color="#64748b", width=1)))
    fig.update_layout(height=440, margin=dict(l=10, r=10, t=10, b=10), xaxis_rangeslider_visible=False)
    st.plotly_chart(fig, width="stretch")


def render_candidate_page(df: pd.DataFrame, scan_rows: list[dict[str, Any]], max_rows: int) -> None:
    display = df.copy()
    defaults = {
        "put_call_ratio": np.nan,
        "news_summary": "No trusted 24h news",
    }
    for column, default in defaults.items():
        if column not in display:
            display[column] = default

    for column in ["change_pct", "relative_volume", "rsi14", "atr_pct", "return_20d", "distance_to_20d_high", "pullback_to_ema20_pct", "put_call_ratio"]:
        if column in display:
            digits = 1 if column == "rsi14" else 2
            display[column] = display[column].apply(lambda value: format_number(value, digits))
    display["close"] = display["close"].apply(lambda value: f"${value:,.2f}" if is_valid_number(value) else "n/a")

    st.subheader("Long Swing Candidates")
    st.dataframe(
        display[
            [
                "symbol",
                "setup",
                "score",
                "close",
                "change_pct",
                "relative_volume",
                "rsi14",
                "atr_pct",
                "return_20d",
                "distance_to_20d_high",
                "pullback_to_ema20_pct",
                "put_call_ratio",
                "price_action",
                "news_summary",
            ]
        ].head(max_rows),
        width="stretch",
        hide_index=True,
    )

    selected_symbol = st.selectbox("Inspect candidate", options=df["symbol"].tolist(), key="candidate_symbol")
    selected = next((item for item in scan_rows if item["symbol"] == selected_symbol), None)
    if not selected:
        return

    st.markdown("**Why it stands out**")
    st.write(" - " + "\n - ".join(selected.get("reasons", [])) if selected.get("reasons") else "No strong signals identified.")
    render_price_chart(selected_symbol)


def render_holdings_page(watchlist: list[str]) -> None:
    st.subheader("Holdings / Sector Review")
    holdings_text = st.text_input("Holdings", value=", ".join(CURRENT_HOLDINGS))
    holdings = [item.strip().upper() for item in holdings_text.split(",") if item.strip()]
    sector_symbols = st.multiselect("Add comparison symbols", options=watchlist, default=[s for s in ["QQQ", "SPY", "AVGO", "QCOM", "GOOGL"] if s in watchlist])
    symbols = list(dict.fromkeys(holdings + sector_symbols))

    performance = pd.DataFrame(build_performance_rows(symbols))
    if performance.empty:
        st.warning("No holdings or sector symbols selected.")
        return
    display = performance.copy()
    display["close"] = display["close"].apply(lambda value: f"${value:,.2f}" if is_valid_number(value) else "n/a")
    for column in ["1D", "5D", "1M", "3M", "YTD"]:
        display[column] = display[column].apply(format_pct)
    st.dataframe(display, width="stretch", hide_index=True)

    chart_symbol = st.selectbox("Chart holding/comparison", options=symbols, key="holding_chart_symbol")
    render_price_chart(chart_symbol)


def render_holdings_fa_page() -> None:
    st.set_page_config(page_title="Holdings FA Review", layout="wide")
    st.title("Holdings FA Review")
    st.caption("Current holdings review for fundamentals, earnings risk, recent catalysts, and your longer-term thesis notes.")

    holdings_text = st.text_input("Current holdings", value=", ".join(CURRENT_HOLDINGS))
    holdings = [item.strip().upper() for item in holdings_text.split(",") if item.strip()]
    if not holdings:
        st.warning("Add at least one holding symbol.")
        return

    performance = pd.DataFrame(build_performance_rows(holdings))
    fundamentals = pd.DataFrame(build_fundamental_rows(holdings))

    if not performance.empty:
        perf_display = performance.copy()
        perf_display["close"] = perf_display["close"].apply(lambda value: f"${value:,.2f}" if is_valid_number(value) else "n/a")
        for column in ["1D", "5D", "1M", "3M", "YTD"]:
            perf_display[column] = perf_display[column].apply(format_pct)
        st.subheader("Performance")
        st.dataframe(perf_display, width="stretch", hide_index=True)

    if not fundamentals.empty:
        fa_display = fundamentals.copy()
        fa_display["market_cap"] = fa_display["market_cap"].apply(format_currency)
        fa_display["trailing_pe"] = fa_display["trailing_pe"].apply(lambda value: format_number(value, 1))
        fa_display["beta"] = fa_display["beta"].apply(lambda value: format_number(value, 2))
        st.subheader("Fundamental Snapshot")
        st.dataframe(fa_display, width="stretch", hide_index=True)

    selected = st.selectbox("Review holding", options=holdings, key="holdings_fa_symbol")
    snap = get_price_snapshot(selected)
    fundamentals_for_symbol = fetch_fundamentals(selected)
    news = fetch_news(selected)
    score, reasons, setup = score_swing_candidate(snap, fundamentals_for_symbol, news)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Setup", setup, f"Score {score}")
    col2.metric("1M", format_pct(snap.get("return_20d")), "20 trading days")
    col3.metric("YTD", format_pct(snap.get("return_ytd")), "")
    col4.metric("Earnings", fundamentals_for_symbol.get("earnings_date") or "n/a", "")

    render_price_chart(selected)

    left, right = st.columns(2)
    with left:
        st.markdown("**Technical / Price Action**")
        st.write(" - " + "\n - ".join(reasons) if reasons else "No strong current setup.")
    with right:
        st.markdown("**Recent News**")
        if news:
            for item in news[:5]:
                title = item.get("title") or "Untitled"
                st.write(f"- [{title}]({item.get('url')})" if item.get("url") else f"- {title}")
        else:
            st.info("Set POLYGON_API_KEY to load recent headlines.")

    st.subheader("Longer-Term FA Notes")
    st.text_area("Earnings notes, news takeaways, thesis, risks, invalidation", height=220, key=f"fa_notes_{selected}")


def render_backtest_page(watchlist: list[str] | None = None) -> None:
    st.set_page_config(page_title="Swing Backtesting", layout="wide")
    st.title("Swing Backtesting")
    st.caption("Research tool for comparing rule behavior on historical daily bars. Results are not predictions.")

    symbols = watchlist or load_watchlist("watchlist.csv")
    with st.sidebar:
        symbol = st.selectbox("Symbol", options=symbols, index=0)
        initial_cash = st.number_input("Initial cash", min_value=1000.0, max_value=1_000_000.0, value=10_000.0, step=1000.0)
        max_hold_days = st.slider("Max hold days", min_value=3, max_value=60, value=20)
        stop_atr = st.slider("Stop ATR", min_value=0.5, max_value=5.0, value=2.0, step=0.25)
        target_atr = st.slider("Target ATR", min_value=0.5, max_value=8.0, value=3.0, step=0.25)
        min_rsi = st.slider("Min RSI", min_value=35.0, max_value=65.0, value=50.0, step=1.0)
        max_rsi = st.slider("Max RSI", min_value=55.0, max_value=85.0, value=70.0, step=1.0)
        min_relative_volume = st.slider("Min relative volume", min_value=0.5, max_value=3.0, value=1.0, step=0.1)
        max_breakout_distance_pct = st.slider("Max distance to 20D high", min_value=0.0, max_value=15.0, value=5.0, step=0.5)

    result = run_swing_backtest(
        symbol=symbol,
        initial_cash=initial_cash,
        max_hold_days=max_hold_days,
        stop_atr=stop_atr,
        target_atr=target_atr,
        min_rsi=min_rsi,
        max_rsi=max_rsi,
        min_relative_volume=min_relative_volume,
        max_breakout_distance_pct=max_breakout_distance_pct,
    )
    summary = result["summary"]
    if summary.get("error"):
        st.warning(summary["error"])
        return

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Return", format_pct(summary["total_return_pct"]))
    col2.metric("Buy & Hold", format_pct(summary["buy_hold_return_pct"]))
    col3.metric("Trades", str(summary["trades"]))
    col4.metric("Max Drawdown", format_pct(summary["max_drawdown_pct"]))

    equity = result["equity"]
    if not equity.empty:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=equity.index, y=equity["equity"], mode="lines", name="Strategy equity"))
        fig.update_layout(height=360, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, width="stretch")

    trades = pd.DataFrame(result["trades"])
    st.subheader("Trades")
    if trades.empty:
        st.info("No trades matched these rules.")
    else:
        display = trades.copy()
        for column in ["entry_price", "exit_price", "return_pct"]:
            display[column] = display[column].apply(lambda value: format_number(value, 2))
        st.dataframe(display, width="stretch", hide_index=True)


def render_scan_history_page() -> None:
    st.set_page_config(page_title="Scan History", layout="wide")
    st.title("Scan History")
    st.caption(f"Saved dashboard scans from {SCAN_HISTORY_DIR}.")

    snapshots = list_scan_history()
    if not snapshots:
        st.info("No saved scans yet. Use Save current scan on the main dashboard.")
        return

    selected = st.selectbox("Saved scan", options=snapshots, format_func=lambda path: path.name)
    payload = load_scan_history(selected)
    st.write({"generated_at": payload.get("generated_at"), "label": payload.get("label")})

    items = payload.get("items") or []
    if not items:
        st.warning("This saved scan has no items.")
        return
    df = pd.DataFrame(items)
    st.dataframe(df, width="stretch", hide_index=True)


def render_deep_dive_page(watchlist: list[str]) -> None:
    st.subheader("Technical + FA Deep Dive")
    symbol = st.selectbox("Symbol", options=watchlist, key="deep_dive_symbol")
    snap = get_price_snapshot(symbol)
    fundamentals = fetch_fundamentals(symbol)
    news = fetch_news(symbol)
    score, reasons, setup = score_swing_candidate(snap, fundamentals, news)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Setup", setup, f"Score {score}")
    col2.metric("Close", f"${snap.get('close', np.nan):,.2f}" if is_valid_number(snap.get("close")) else "n/a", format_pct(snap.get("change_pct")))
    col3.metric("ATR %", format_pct(snap.get("atr_pct")), "volatility")
    col4.metric("Rel Vol", format_number(snap.get("relative_volume"), 2), "vs 20D avg")

    render_price_chart(symbol)

    left, right = st.columns([1.1, 1])
    with left:
        st.markdown("**Technical Read**")
        st.write(" - " + "\n - ".join(reasons) if reasons else "No strong technical signal.")
        st.markdown("**Al Brooks-inspired price action notes**")
        st.write(" - " + "\n - ".join(snap.get("price_action", {}).get("notes", [])))

    with right:
        st.markdown("**Fundamental Snapshot**")
        st.write(
            {
                "sector": fundamentals.get("sector"),
                "industry": fundamentals.get("industry"),
                "market_cap": format_currency(fundamentals.get("market_cap")),
                "trailing_pe": format_number(fundamentals.get("pe"), 1),
                "beta": format_number(fundamentals.get("beta"), 2),
                "earnings_date": fundamentals.get("earnings_date") or "n/a",
            }
        )
        st.markdown("**News**")
        if news:
            for item in news[:5]:
                title = item.get("title") or "Untitled"
                st.write(f"- [{title}]({item.get('url')})" if item.get("url") else f"- {title}")
        else:
            st.info("Set POLYGON_API_KEY to load recent headlines.")

    st.markdown("**Your FA Notes / Earnings Read**")
    notes = st.text_area("Paste earnings notes, news excerpts, or your own thesis", height=180)
    if notes.strip():
        positives = ["beat", "raise", "growth", "margin", "guidance", "backlog", "free cash flow", "ai", "cloud", "demand"]
        risks = ["miss", "cut", "decline", "margin pressure", "debt", "lawsuit", "regulatory", "competition", "inventory", "slowdown"]
        note_lower = notes.lower()
        st.write(
            {
                "positive_terms_found": [term for term in positives if term in note_lower],
                "risk_terms_found": [term for term in risks if term in note_lower],
                "review_prompt": "Decide whether this changes the longer-term thesis, invalidation level, or position sizing before acting.",
            }
        )


def render_dashboard() -> None:
    st.set_page_config(page_title="Daily Watchlist Dashboard", layout="wide")
    st.title("Daily Watchlist Thesis Dashboard")
    st.caption("Decision-support report for watchlist review. It does not place trades or give financial advice.")

    watchlist_path = "watchlist.csv"
    watchlist = load_watchlist(watchlist_path)

    st.sidebar.selectbox("Run mode", ["morning", "evening", "custom"], index=0)
    page = st.sidebar.radio("Page", ["Candidates", "Holdings / Sector", "Deep Dive"], index=0)
    max_rows = st.sidebar.slider("Visible candidates", min_value=5, max_value=25, value=12)
    include_fundamentals = st.sidebar.checkbox("Load fundamentals in scan", value=False)
    include_news = st.sidebar.checkbox("Load news in scan", value=False)
    save_current_scan = st.sidebar.button("Save current scan")

    render_market_context()

    scan_rows = build_watchlist_scan(watchlist, include_fundamentals=include_fundamentals, include_news=include_news)
    if save_current_scan and scan_rows:
        saved_path = save_scan_history(scan_rows, label="watchlist")
        st.sidebar.success(f"Saved {saved_path.name}")

    df = pd.DataFrame(scan_rows)
    if df.empty:
        st.warning("No symbols were loaded. Update watchlist.csv with your tickers.")
        return

    if page == "Candidates":
        render_candidate_page(df, scan_rows, max_rows)
    elif page == "Holdings / Sector":
        render_holdings_page(watchlist)
    else:
        render_deep_dive_page(watchlist)


if __name__ == "__main__":
    render_dashboard()
