from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError, as_completed
from typing import Any

from .data_sources import fetch_fundamentals, fetch_news, fetch_snapshots_concurrent, get_price_snapshot, is_valid_number
from .position_rating import rate_position
from .scoring import make_scan_row, score_swing_candidate

# yfinance's unofficial fundamentals endpoint occasionally gets rate-limited and a single call
# can hang well past what's reasonable for a page load. Bound the WHOLE batch by wall-clock
# time (not per-symbol) so a handful of throttled symbols can't stall the page for minutes —
# whatever hasn't answered by the deadline just comes back empty for this page load. Abandoned
# calls keep running in the background and still warm fetch_fundamentals's own cache for later.
BATCH_TIMEOUT_SECONDS = 15


def _fetch_concurrently(symbols: list[str], fetch_fn) -> dict[str, Any]:
    if not symbols:
        return {}
    results: dict[str, Any] = {symbol: {} for symbol in symbols}
    # Not a context manager on purpose: shutdown(wait=True) on __exit__ would block on any
    # straggler future even after we've already given up waiting on it below.
    executor = ThreadPoolExecutor(max_workers=min(10, len(symbols)))
    try:
        futures = {executor.submit(fetch_fn, symbol): symbol for symbol in symbols}
        try:
            for future in as_completed(futures, timeout=BATCH_TIMEOUT_SECONDS):
                symbol = futures[future]
                try:
                    results[symbol] = future.result()
                except Exception:
                    results[symbol] = {}
        except FutureTimeoutError:
            pass  # remaining symbols stay {} for this page load
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return results


def build_watchlist_scan(watchlist: list[str], include_fundamentals: bool = False, include_news: bool = False) -> list[dict[str, Any]]:
    unique_symbols = list(dict.fromkeys(symbol.strip().upper() for symbol in watchlist if symbol.strip()))
    snapshots = fetch_snapshots_concurrent(unique_symbols)
    present_symbols = [symbol for symbol in unique_symbols if snapshots.get(symbol)]

    fundamentals_by_symbol = _fetch_concurrently(present_symbols, fetch_fundamentals) if include_fundamentals else {}
    news_by_symbol = _fetch_concurrently(present_symbols, fetch_news) if include_news else {}

    rows = []
    for symbol in present_symbols:
        snap = snapshots[symbol]
        fundamentals = fundamentals_by_symbol.get(symbol, {})
        news = news_by_symbol.get(symbol, [])
        score, reasons, setup = score_swing_candidate(snap, fundamentals, news)
        rows.append(make_scan_row(symbol, snap, fundamentals, news, score, reasons, setup))

    return sorted(rows, key=lambda r: (-r["score"], -float(r.get("relative_volume") or 0), -float(r.get("return_20d") or 0)))


def _trend_label(snap: dict[str, Any]) -> str:
    """Same 50D/200D relationship the position rating leans on most heavily, so this label
    never contradicts the Recommendation column sitting next to it."""
    close = snap.get("close")
    sma50 = snap.get("sma50")
    sma200 = snap.get("sma200")
    if not (is_valid_number(close) and is_valid_number(sma50) and is_valid_number(sma200)):
        return "n/a"
    if close > sma50 > sma200:
        return "Uptrend"
    if close < sma50 and close < sma200:
        return "Downtrend"
    return "Mixed"


def build_performance_rows(symbols: list[str]) -> list[dict[str, Any]]:
    rows = []
    for symbol in symbols:
        snap = get_price_snapshot(symbol)
        if not snap:
            rows.append({"symbol": symbol, "status": "no data", "recommendation": "n/a"})
            continue
        rating = rate_position(snap)
        rows.append(
            {
                "symbol": symbol,
                "close": snap.get("close"),
                "1D": snap.get("change_pct"),
                "5D": snap.get("return_5d"),
                "1M": snap.get("return_20d"),
                "3M": snap.get("return_60d"),
                "YTD": snap.get("return_ytd"),
                "trend": _trend_label(snap),
                "price_action": "; ".join(snap.get("price_action", {}).get("notes", [])[:2]),
                "recommendation": rating["rating"],
                "recommendation_score": rating["score"],
            }
        )
    return rows


def build_fundamental_rows(symbols: list[str]) -> list[dict[str, Any]]:
    snapshots = fetch_snapshots_concurrent(symbols)
    fundamentals_by_symbol = _fetch_concurrently(symbols, fetch_fundamentals)
    news_by_symbol = _fetch_concurrently(symbols, fetch_news)

    rows = []
    for symbol in symbols:
        snap = snapshots.get(symbol, {})
        fundamentals = fundamentals_by_symbol.get(symbol, {})
        news = news_by_symbol.get(symbol, [])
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
