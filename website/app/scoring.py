from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import config, storage
from .data_sources import get_sector_snapshots, is_valid_number
from .strategy import long_swing_plan, suggest_strategies
from .news_analysis import analyze_catalysts
from .position_rating import rate_position

try:
    from .personal_analysis import custom_technical_notes, custom_technical_score
except Exception:
    custom_technical_notes = None
    custom_technical_score = None


def score_swing_candidate(snap: dict[str, Any], fundamentals: dict[str, Any], news: list[dict[str, str]]) -> tuple[int, list[str], str]:
    score = 0
    reasons: list[str] = []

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

    # Extra technical breadth beyond MA/volume/RSI/MACD.
    if is_valid_number(snap.get("stoch_k")) and is_valid_number(snap.get("stoch_d")) and 20 <= snap["stoch_k"] <= 80 and snap["stoch_k"] >= snap["stoch_d"]:
        score += 1
        reasons.append("stochastic %K above %D, momentum turning up")
    if is_valid_number(snap.get("adx")) and snap["adx"] >= 20 and is_valid_number(snap.get("plus_di")) and is_valid_number(snap.get("minus_di")) and snap["plus_di"] > snap["minus_di"]:
        score += 1
        reasons.append("ADX confirms a real trend (not just chop)")
    if snap.get("obv_trend") == "rising":
        score += 1
        reasons.append("on-balance volume confirms buying pressure")
    if is_valid_number(snap.get("relative_strength_trend_pct")) and snap["relative_strength_trend_pct"] > 0:
        score += 1
        reasons.append("outperforming SPY over the last month (relative strength)")
    if is_valid_number(snap.get("bb_pct_b")) and 0.5 <= snap["bb_pct_b"] <= 1.05 and is_valid_number(snap.get("bb_bandwidth")) and snap["bb_bandwidth"] < 0.12:
        reasons.append("Bollinger Band squeeze near the upper band, watch for a volatility expansion")

    price_action = snap.get("price_action", {})
    score += int(price_action.get("bull_score", 0))
    if price_action.get("bull_score", 0) > price_action.get("bear_score", 0):
        reasons.extend(price_action.get("notes", [])[:2])
    elif price_action.get("bear_score", 0) > 0:
        reasons.append("price action has caution flags: " + "; ".join(price_action.get("notes", [])[:2]))

    if price_action.get("breakout_pullback"):
        score += 2
        reasons.append(price_action["breakout_pullback"])
    if price_action.get("always_in") == "long":
        score += 1
        reasons.append("Al Brooks always-in read: long")
    if price_action.get("spike_and_channel") and "bullish" in price_action["spike_and_channel"]:
        score += 1
        reasons.append(price_action["spike_and_channel"])
    if price_action.get("wedge_warning"):
        reasons.append("caution: " + price_action["wedge_warning"])
    if price_action.get("double_pattern"):
        reasons.append("caution: " + price_action["double_pattern"])

    if news:
        # The presence of a headline says nothing about its direction or materiality.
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

    if score >= 10:
        setup = "A-watch"
    elif score >= 7:
        setup = "B-watch"
    elif score >= 4:
        setup = "Developing"
    else:
        setup = "Avoid/Wait"

    return score, reasons, setup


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
        "company_name": fundamentals.get("company_name") or symbol,
        "fundamentals_available": any(is_valid_number(fundamentals.get(key)) for key in ("market_cap", "pe", "revenue_growth", "earnings_growth")),
        "price_as_of": snap.get("price_as_of"),
        "fetched_at": snap.get("fetched_at"),
        "price_source": snap.get("price_source"),
        "swing_plan": long_swing_plan(snap),
        "position_rating": rate_position(snap, fundamentals),
        "catalysts": analyze_catalysts(news),
        "revenue_growth": fundamentals.get("revenue_growth"),
        "earnings_growth": fundamentals.get("earnings_growth"),
        "profit_margin": fundamentals.get("profit_margin"),
        "free_cash_flow": fundamentals.get("free_cash_flow"),
        "ticker": snap.get("ticker"),
        "close": snap.get("close"),
        "change_pct": snap.get("change_pct"),
        "volume": snap.get("volume"),
        "relative_volume": snap.get("relative_volume"),
        "rsi14": snap.get("rsi14"),
        "stoch_k": snap.get("stoch_k"),
        "adx": snap.get("adx"),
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
        "relative_strength_trend_pct": snap.get("relative_strength_trend_pct"),
        "price_action": "; ".join(snap.get("price_action", {}).get("notes", [])),
        "always_in": snap.get("price_action", {}).get("always_in"),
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
        "tags": storage.get_tags_for_symbol(symbol),
        "strategy_fits": [s["name"] for s in suggest_strategies(snap, fundamentals) if s["applies"]],
    }


def rank_sectors() -> list[dict[str, Any]]:
    """Approximate sector rotation / 'smart money' flow from free sector-ETF price data
    (relative strength vs SPY). This is a price-based proxy, not real institutional order
    flow or 13F data."""
    snapshots = get_sector_snapshots()
    benchmark = snapshots.get(config.BENCHMARK_SYMBOL, {})
    rows = []
    for etf, name in config.SECTOR_ETFS.items():
        snap = snapshots.get(etf, {})
        if not snap:
            continue
        row = {
            "etf": etf,
            "sector": name,
            "return_5d": snap.get("return_5d"),
            "return_20d": snap.get("return_20d"),
            "return_60d": snap.get("return_60d"),
        }
        for horizon, key in (("return_5d", "rs_5d"), ("return_20d", "rs_20d"), ("return_60d", "rs_60d")):
            sector_val = snap.get(horizon)
            bench_val = benchmark.get(horizon)
            if is_valid_number(sector_val) and is_valid_number(bench_val):
                row[key] = sector_val - bench_val
            else:
                row[key] = np.nan
        improving = is_valid_number(row["rs_5d"]) and is_valid_number(row["rs_20d"]) and row["rs_5d"] > row["rs_20d"]
        row["improving"] = bool(improving)
        rows.append(row)

    return sorted(rows, key=lambda r: (-(r["rs_20d"] if is_valid_number(r["rs_20d"]) else -999)))
