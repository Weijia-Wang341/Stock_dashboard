from __future__ import annotations

import math
import os
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from . import config
from .cache import TTLCache, ttl_cache
from .indicators import (
    compute_adx,
    compute_atr,
    compute_bollinger_bands,
    compute_fibonacci_retracement,
    compute_macd,
    compute_obv,
    compute_pivot_levels,
    compute_relative_strength,
    compute_rsi,
    compute_stochastic,
    detect_gap,
)
from .price_action import analyze_price_action
from .news_analysis import normalize_news

_SESSION = requests.Session()
_SESSION.headers.update(
    {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/537.36",
        "Accept": "application/json,text/plain,*/*",
    }
)


def get_ticker_for_symbol(symbol: str) -> str:
    symbol = symbol.strip().upper()
    return config.TICKER_ALIASES.get(symbol, symbol)


def is_valid_number(value: Any) -> bool:
    return isinstance(value, (int, float, np.integer, np.floating)) and not pd.isna(value)


def _value_at(values: Any, index: int) -> float | None:
    if not values or index >= len(values):
        return None
    value = values[index]
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def fetch_json(url: str, timeout: int = 20) -> dict[str, Any]:
    response = _SESSION.get(url, timeout=timeout)
    response.raise_for_status()
    return response.json()


@ttl_cache(config.PRICE_SNAPSHOT_TTL_SECONDS)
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
    try:
        exchange_tz = ZoneInfo(raw.get("meta", {}).get("exchangeTimezoneName") or "America/New_York")
    except (KeyError, ValueError):
        exchange_tz = timezone.utc
    timestamps = raw.get("timestamp") or []
    quote = (raw.get("indicators", {}).get("quote") or [{}])[0]

    bars = []
    for index, ts in enumerate(timestamps):
        row = {
            "date": datetime.fromtimestamp(ts, exchange_tz).strftime("%Y-%m-%d"),
            "open": _value_at(quote.get("open"), index),
            "high": _value_at(quote.get("high"), index),
            "low": _value_at(quote.get("low"), index),
            "close": _value_at(quote.get("close"), index),
            "volume": _value_at(quote.get("volume"), index),
        }
        if all(row[key] is not None for key in ("open", "high", "low", "close")):
            bars.append(row)

    if not bars:
        return pd.DataFrame()

    hist = pd.DataFrame(bars)
    hist["date"] = pd.to_datetime(hist["date"])
    hist = hist.set_index("date").sort_index()
    return hist[["open", "high", "low", "close", "volume"]].copy()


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


@ttl_cache(config.PRICE_SNAPSHOT_TTL_SECONDS)
def get_price_snapshot(symbol: str) -> dict[str, Any]:
    ticker = get_ticker_for_symbol(symbol)
    hist = download_history(ticker)
    if hist.empty:
        return {}

    latest = hist.iloc[-1]
    prev = hist.iloc[-2] if len(hist) > 1 else hist.iloc[-1]
    close_price = float(latest.get("close", np.nan))
    prev_close = float(prev.get("close", np.nan))
    volume = float(latest.get("volume", np.nan))
    change_pct = ((close_price / prev_close) - 1.0) * 100 if prev_close else np.nan

    close = hist["close"]
    sma20 = float(close.rolling(20).mean().iloc[-1]) if not close.empty else np.nan
    sma50 = float(close.rolling(50).mean().iloc[-1]) if not close.empty else np.nan
    sma200 = float(close.rolling(200).mean().iloc[-1]) if not close.empty else np.nan
    ema20_series = close.ewm(span=20, adjust=False).mean()
    ema20 = float(ema20_series.iloc[-1])

    rsi = compute_rsi(close)
    macd, signal, histo = compute_macd(close)
    atr = compute_atr(hist)
    bbands = compute_bollinger_bands(close)
    percent_k, percent_d = compute_stochastic(hist)
    adx = compute_adx(hist)
    obv = compute_obv(hist)
    pivots = compute_pivot_levels(hist)
    fib = compute_fibonacci_retracement(hist)
    gap = detect_gap(hist)

    avg_volume_20 = hist["volume"].rolling(20).mean()
    high_20 = hist["high"].rolling(20).max()
    low_20 = hist["low"].rolling(20).min()
    high_50 = hist["high"].rolling(50).max()

    latest_avg_volume_20 = float(avg_volume_20.iloc[-1]) if not avg_volume_20.empty else np.nan
    relative_volume = volume / latest_avg_volume_20 if latest_avg_volume_20 else np.nan
    latest_high_20 = float(high_20.iloc[-1]) if not high_20.empty else np.nan
    distance_to_20d_high = ((latest_high_20 / close_price) - 1.0) * 100 if close_price else np.nan
    pullback_to_ema20_pct = ((close_price / ema20) - 1.0) * 100 if ema20 else np.nan
    latest_atr = float(atr.iloc[-1]) if not atr.empty else np.nan
    atr_pct = (latest_atr / close_price) * 100 if close_price else np.nan

    relative_strength_vs_spy = np.nan
    rs_trend = np.nan
    if symbol.upper() != config.BENCHMARK_SYMBOL:
        benchmark_hist = download_history(config.BENCHMARK_SYMBOL)
        if not benchmark_hist.empty:
            rs_line = compute_relative_strength(close, benchmark_hist["close"])
            if len(rs_line) > 20:
                relative_strength_vs_spy = float(rs_line.iloc[-1])
                rs_trend = ((rs_line.iloc[-1] / rs_line.iloc[-20]) - 1.0) * 100 if rs_line.iloc[-20] else np.nan

    price_action = analyze_price_action(hist)

    return {
        "symbol": symbol,
        "ticker": ticker,
        "price_as_of": hist.index[-1].strftime("%Y-%m-%d"),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "price_source": "Yahoo Finance daily bars",
        "open": float(latest.get("open", np.nan)),
        "close": close_price,
        "high": float(latest.get("high", np.nan)),
        "low": float(latest.get("low", np.nan)),
        "prev_close": prev_close,
        "change_pct": change_pct,
        "volume": volume,
        "sma20": sma20,
        "sma50": sma50,
        "sma200": sma200,
        "ema20": ema20,
        "rsi14": float(rsi.iloc[-1]) if not rsi.empty else np.nan,
        "macd": float(macd.iloc[-1]) if not macd.empty else np.nan,
        "signal": float(signal.iloc[-1]) if not signal.empty else np.nan,
        "macd_hist": float(histo.iloc[-1]) if not histo.empty else np.nan,
        "atr14": latest_atr,
        "atr_pct": atr_pct,
        "avg_volume_20": latest_avg_volume_20,
        "relative_volume": relative_volume,
        "high_20": latest_high_20,
        "low_20": float(low_20.iloc[-1]) if not low_20.empty else np.nan,
        "high_50": float(high_50.iloc[-1]) if not high_50.empty else np.nan,
        "distance_to_20d_high": distance_to_20d_high,
        "pullback_to_ema20_pct": pullback_to_ema20_pct,
        "return_5d": compute_return_pct(close, 5),
        "return_20d": compute_return_pct(close, 20),
        "return_60d": compute_return_pct(close, 60),
        "return_ytd": compute_ytd_return_pct(close),
        "bb_upper": float(bbands["upper"].iloc[-1]) if not bbands["upper"].empty else np.nan,
        "bb_lower": float(bbands["lower"].iloc[-1]) if not bbands["lower"].empty else np.nan,
        "bb_pct_b": float(bbands["pct_b"].iloc[-1]) if not bbands["pct_b"].empty else np.nan,
        "bb_bandwidth": float(bbands["bandwidth"].iloc[-1]) if not bbands["bandwidth"].empty else np.nan,
        "stoch_k": float(percent_k.iloc[-1]) if not percent_k.empty and not pd.isna(percent_k.iloc[-1]) else np.nan,
        "stoch_d": float(percent_d.iloc[-1]) if not percent_d.empty and not pd.isna(percent_d.iloc[-1]) else np.nan,
        "adx": float(adx["adx"].iloc[-1]) if not adx["adx"].empty and not pd.isna(adx["adx"].iloc[-1]) else np.nan,
        "plus_di": float(adx["plus_di"].iloc[-1]) if not adx["plus_di"].empty and not pd.isna(adx["plus_di"].iloc[-1]) else np.nan,
        "minus_di": float(adx["minus_di"].iloc[-1]) if not adx["minus_di"].empty and not pd.isna(adx["minus_di"].iloc[-1]) else np.nan,
        "obv_trend": "rising" if len(obv) > 5 and obv.iloc[-1] > obv.iloc[-5] else "falling",
        "pivots": pivots,
        "fibonacci": fib,
        "gap": gap,
        "relative_strength_vs_spy": relative_strength_vs_spy,
        "relative_strength_trend_pct": rs_trend,
        "price_action": price_action,
        "history": hist,
    }


_FUNDAMENTALS_CACHE = TTLCache(config.FUNDAMENTALS_TTL_SECONDS)


def fetch_fundamentals(symbol: str) -> dict[str, Any]:
    hit, cached = _FUNDAMENTALS_CACHE.get(symbol)
    if hit:
        return cached

    ticker = get_ticker_for_symbol(symbol)
    try:
        stock = yf.Ticker(ticker)
        info = stock.info or {}
    except Exception:
        info = {}

    result = {
        "company_name": info.get("longName") or info.get("shortName") or symbol,
        "revenue_growth": info.get("revenueGrowth"),
        "earnings_growth": info.get("earningsGrowth"),
        "profit_margin": info.get("profitMargins"),
        "free_cash_flow": info.get("freeCashflow"),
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
    # Only cache a real result. A rate-limited/transient failure returns an "N/A" shell here —
    # caching that for hours would make the app look permanently broken for that symbol.
    if info:
        _FUNDAMENTALS_CACHE.set(symbol, result)
    return result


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


def _fetch_polygon_news(symbol: str) -> list[dict[str, Any]]:
    api_key = os.getenv("POLYGON_API_KEY", "").strip()
    if not api_key:
        return []
    ticker = get_ticker_for_symbol(symbol)
    try:
        since = pd.Timestamp.utcnow() - pd.Timedelta(hours=config.NEWS_LOOKBACK_HOURS)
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
        resp = _SESSION.get(url, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        return normalize_news(data.get("results", []), ticker)
    except Exception:
        return []


@ttl_cache(config.NEWS_TTL_SECONDS)
def fetch_news(symbol: str) -> list[dict[str, Any]]:
    news = _fetch_polygon_news(symbol)
    if news:
        return news
    try:
        ticker = get_ticker_for_symbol(symbol)
        params = urllib.parse.urlencode({"q": ticker, "quotesCount": 0, "newsCount": 20})
        payload = fetch_json(f"https://query1.finance.yahoo.com/v1/finance/search?{params}", timeout=12)
        return normalize_news(payload.get("news") or [], ticker)
    except Exception:
        return []


@ttl_cache(config.MARKET_CONTEXT_TTL_SECONDS)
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


@ttl_cache(config.SECTOR_TTL_SECONDS)
def get_sector_snapshots() -> dict[str, dict[str, Any]]:
    symbols = list(config.SECTOR_ETFS.keys()) + [config.BENCHMARK_SYMBOL]
    snapshots: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=min(10, len(symbols))) as executor:
        futures = {executor.submit(get_price_snapshot, symbol): symbol for symbol in symbols}
        for future in as_completed(futures):
            symbol = futures[future]
            try:
                snapshots[symbol] = future.result()
            except Exception:
                snapshots[symbol] = {}
    return snapshots


def fetch_snapshots_concurrent(symbols: list[str]) -> dict[str, dict[str, Any]]:
    unique_symbols = list(dict.fromkeys(symbol.strip().upper() for symbol in symbols if symbol.strip()))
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
    return snapshots
