"""Rule-based buy/hold/sell rating for stocks you already own.

Only meant for the Holdings page — a technical read on what to do with a position you
hold, not a signal to open a new position (that's what setup/score on Candidates is for).
Purely a composite of the same technical signals used elsewhere in the app (trend, RSI,
MACD, Al Brooks price-action read, relative strength) collapsed into one actionable label.
Not financial advice — confirm your own thesis, sizing, and risk plan before acting.
"""

from __future__ import annotations

from typing import Any

from .data_sources import is_valid_number

DISCLAIMER = (
    "Rule-based technical read on an existing position, not financial advice. It does not "
    "know your cost basis, tax situation, or risk tolerance — confirm your own thesis and "
    "risk plan before acting, especially before considering a short."
)

RATING_ORDER = ["Strong Buy", "Buy", "Hold", "Sell / Trim", "Strong Sell", "Short (advanced, high risk)"]


def _lower_first(text: str) -> str:
    return text[0].lower() + text[1:] if text else text


def _plain_summary(rating: str, reasons: list[str]) -> str:
    """One plain-English sentence combining the rating with the 1-2 biggest drivers behind
    it, so you don't have to parse the full bullet list just to get the gist."""
    skip_prefixes = ("No strong signal", "No price data", "Earnings coming up", "Severe technical breakdown")
    top = [r for r in reasons if not r.startswith(skip_prefixes)][:2]
    if not top:
        return f"{rating}: no strong signal either way."
    if len(top) == 1:
        body = _lower_first(top[0])
    else:
        body = _lower_first(top[0]) + ", and " + _lower_first(top[1])
    return f"{rating}: {body}."


def rate_position(snap: dict[str, Any], fundamentals: dict[str, Any] | None = None) -> dict[str, Any]:
    if not snap:
        return {
            "rating": "Hold",
            "score": 0,
            "summary": "Hold — no price data available.",
            "reasons": ["No price data available."],
            "short_candidate": False,
            "disclaimer": DISCLAIMER,
        }

    fundamentals = fundamentals or {}
    price_action = snap.get("price_action", {})
    close = snap.get("close")
    sma50 = snap.get("sma50")
    sma200 = snap.get("sma200")
    rsi = snap.get("rsi14")
    macd_hist = snap.get("macd_hist")
    distance_to_20d_high = snap.get("distance_to_20d_high")
    pullback_to_ema20 = snap.get("pullback_to_ema20_pct")
    relative_strength_trend = snap.get("relative_strength_trend_pct")
    always_in = price_action.get("always_in")
    trend_state = price_action.get("trend_state")
    bull_score = price_action.get("bull_score", 0)
    bear_score = price_action.get("bear_score", 0)
    breakout_pullback = price_action.get("breakout_pullback")

    score = 0
    reasons: list[str] = []

    if is_valid_number(close) and is_valid_number(sma50) and is_valid_number(sma200) and close > sma50 > sma200:
        score += 3
        reasons.append("Trading above both its 50-day and 200-day average price — a solid, established uptrend")
    elif is_valid_number(close) and is_valid_number(sma200) and close < sma200:
        score -= 3
        reasons.append("Still trading below its 200-day average price — the longer-term trend hasn't turned around")
    elif is_valid_number(close) and is_valid_number(sma50) and close < sma50:
        score -= 2
        reasons.append("Trading below its 50-day average price — losing short-term momentum")

    if always_in == "long":
        score += 2
        reasons.append("Recent price swings (higher highs and higher lows) show buyers in control")
    elif always_in == "short":
        score -= 2
        reasons.append("Recent price swings (lower highs and lower lows) show sellers in control")

    if is_valid_number(rsi):
        if 45 <= rsi <= 70:
            score += 1
            reasons.append(f"Momentum looks healthy (RSI {rsi:.0f}) — not overbought, not oversold")
        elif rsi > 78:
            score -= 1
            reasons.append(f"Looking overbought (RSI {rsi:.0f}) — the rally may be getting ahead of itself")
        elif rsi < 30:
            reasons.append(f"Looking oversold (RSI {rsi:.0f}) — could bounce, but also a sign of real selling pressure")

    if is_valid_number(macd_hist):
        if macd_hist > 0:
            score += 1
            reasons.append("Momentum is building (MACD has turned positive)")
        else:
            score -= 1
            reasons.append("Momentum is fading (MACD has turned negative)")

    if breakout_pullback:
        score += 2
        reasons.append("Pulling back to its 20-day average after a recent breakout — often a good add point")

    if is_valid_number(distance_to_20d_high) and distance_to_20d_high <= 5:
        score += 1
        reasons.append("Near its highest price of the last month — showing real relative strength")

    if bear_score > bull_score:
        score -= 2
        recent_notes = "; ".join(price_action.get("notes", [])[:2])
        reasons.append(f"Recent daily candles lean bearish ({recent_notes})" if recent_notes else "Recent daily candles lean bearish")
    elif bull_score > bear_score:
        score += 1

    if is_valid_number(relative_strength_trend) and relative_strength_trend < 0:
        score -= 1
        reasons.append("Lagging the S&P 500 over the past month — money seems to favor other stocks right now")

    buy_the_dip = (
        is_valid_number(pullback_to_ema20)
        and -3 <= pullback_to_ema20 <= 3
        and is_valid_number(close)
        and is_valid_number(sma200)
        and close > sma200
    )

    short_candidate = (
        score < -7
        and always_in == "short"
        and trend_state == "trend down"
        and is_valid_number(relative_strength_trend)
        and relative_strength_trend < 0
    )

    if score >= 7:
        rating = "Strong Buy"
    elif score >= 4:
        rating = "Buy (buy the dip)" if buy_the_dip else "Buy"
    elif score >= -1:
        rating = "Hold"
    elif score >= -4:
        rating = "Sell / Trim"
    elif short_candidate:
        rating = "Short (advanced, high risk)"
        reasons.append(
            "Severe technical breakdown with the market trend against it — some traders would "
            "consider a short here. This needs share availability to borrow, a strict stop, and "
            "is not appropriate for most accounts."
        )
    else:
        rating = "Strong Sell"

    if fundamentals.get("earnings_date"):
        reasons.append(f"Earnings coming up on {fundamentals['earnings_date']} — expect a bigger-than-usual price swing regardless of this rating")

    reasons = reasons or ["No strong signal either way."]

    return {
        "rating": rating,
        "score": score,
        "summary": _plain_summary(rating, reasons),
        "reasons": reasons,
        "short_candidate": short_candidate,
        "disclaimer": DISCLAIMER,
    }
