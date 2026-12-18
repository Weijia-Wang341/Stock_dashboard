"""Rule-based strategy framing for a symbol at its current price.

Maps the existing technical/fundamental read onto a handful of common trade *shapes*
(scalp, swing call, long-term shares, LEAP call, cash-secured put) so it's easier to see
which style of trade the current setup actually fits — not a recommendation to place any
specific trade. Every strategy carries its own risk profile (theta decay, assignment,
liquidity, leverage) that this doesn't model; confirm your own sizing, expiration choice,
and risk plan before acting on any of it.
"""

from __future__ import annotations

from typing import Any

from .data_sources import is_valid_number

DISCLAIMER = (
    "Educational framing based on your technical/fundamental read, not a recommendation to "
    "place any specific trade. Options strategies carry additional risks (time decay, "
    "assignment, liquidity) beyond owning shares — confirm your own sizing, expiration, and "
    "risk plan first."
)


def _pct_from(close: float, level: float) -> float | None:
    if not is_valid_number(close) or not is_valid_number(level) or level == 0:
        return None
    return ((close / level) - 1.0) * 100


def long_swing_plan(snap: dict[str, Any]) -> dict[str, Any]:
    """Conditional daily-bar scenarios, with explicit invalidation and no win probability."""
    wait = {"name": "Wait for a clearer setup", "trigger": "No qualifying long-swing condition.",
            "entry": None, "stop": None, "target": None, "risk_pct": None}
    required = ("close", "sma200", "ema20", "atr14", "high", "low", "high_20")
    if not all(is_valid_number(snap.get(k)) and snap[k] > 0 for k in required):
        return {**wait, "trigger": "Insufficient price history for entry and invalidation levels."}
    pa = snap.get("price_action") or {}
    if snap["close"] <= snap["sma200"] or pa.get("always_in") != "long" or pa.get("wedge_warning") or pa.get("bear_score", 0) > pa.get("bull_score", 0):
        return {**wait, "trigger": "Wait for buyers to regain control above the long-term trend without a wedge warning."}
    pullback = snap.get("pullback_to_ema20_pct")
    distance = snap.get("distance_to_20d_high")
    if is_valid_number(pullback) and -3 <= pullback <= 3:
        name = "Bull-trend pullback"
        entry = snap["high"] + 0.1 * snap["atr14"]
        stop = min(snap["low"], snap["ema20"]) - 0.25 * snap["atr14"]
        trigger = "Wait for a bullish signal bar and follow-through above its high; cancel if support breaks first."
    elif is_valid_number(distance) and 0 <= distance <= 3:
        name = "Breakout and retest"
        entry = snap["high_20"] + 0.1 * snap["atr14"]
        stop = snap["low"] - 0.25 * snap["atr14"]
        trigger = "Wait for a close above the 20-session high, then a retest that holds. Recalculate levels from the retest bar."
    else:
        return wait
    entry, stop = round(entry, 2), round(stop, 2)
    if not 0 < stop < entry:
        return wait
    risk = entry - stop
    return {"name": name, "trigger": trigger, "entry": entry, "stop": stop,
            "target": round(entry + 2 * risk, 2), "risk_pct": risk / entry * 100}


def suggest_strategies(snap: dict[str, Any], fundamentals: dict[str, Any]) -> list[dict[str, Any]]:
    if not snap:
        return []

    price_action = snap.get("price_action", {})
    close = snap.get("close")
    rsi = snap.get("rsi14")
    atr_pct = snap.get("atr_pct")
    relative_volume = snap.get("relative_volume")
    pullback_to_ema20 = snap.get("pullback_to_ema20_pct")
    always_in = price_action.get("always_in")
    trend_state = price_action.get("trend_state")
    bull_score = price_action.get("bull_score", 0)
    bear_score = price_action.get("bear_score", 0)
    breakout_pullback = price_action.get("breakout_pullback")
    wedge_warning = price_action.get("wedge_warning")

    high_52w = fundamentals.get("fifty_two_week_high")
    low_52w = fundamentals.get("fifty_two_week_low")
    pct_from_high = _pct_from(close, high_52w)
    pct_from_low = _pct_from(close, low_52w)

    strategies = []

    # 1. Scalp / short-term
    scalp_fit = (
        is_valid_number(relative_volume)
        and relative_volume >= 1.5
        and is_valid_number(atr_pct)
        and atr_pct >= 1.5
    )
    strategies.append(
        {
            "key": "scalp",
            "name": "Scalp / short-term",
            "applies": bool(scalp_fit),
            "rationale": (
                [
                    f"Relative volume {relative_volume:.2f}x and ATR {atr_pct:.1f}% of price both point to an "
                    "active, wider-range day — conditions some traders use for a same-day or 1-2 day scalp "
                    "rather than a multi-week hold."
                ]
                if scalp_fit
                else ["Volume/range aren't unusually elevated right now — less of a scalp setup, more of a normal trading day."]
            ),
        }
    )

    # 2. Swing call option
    swing_call_fit = (
        always_in == "long"
        and is_valid_number(rsi)
        and 45 <= rsi <= 70
        and not wedge_warning
        and bull_score >= bear_score
    )
    reasons = []
    if always_in == "long":
        reasons.append("Al Brooks always-in read is long")
    if is_valid_number(rsi):
        reasons.append(f"RSI {rsi:.0f} is constructive without looking exhausted")
    if breakout_pullback:
        reasons.append(breakout_pullback)
    if wedge_warning:
        reasons.append("but " + wedge_warning)
    strategies.append(
        {
            "key": "swing_call",
            "name": "Swing call option",
            "applies": bool(swing_call_fit),
            "rationale": reasons
            if reasons
            else ["Setup doesn't currently support a bullish swing options trade."],
        }
    )

    # 3. Long-term share accumulation
    sma200 = snap.get("sma200")
    long_term_fit = (
        is_valid_number(close)
        and is_valid_number(sma200)
        and close > sma200
        and is_valid_number(pullback_to_ema20)
        and -3 <= pullback_to_ema20 <= 3
    )
    reasons = []
    if long_term_fit:
        reasons.append("Price is above the 200D trend and sitting close to the 20D EMA — a pullback-to-trend entry some use to add core shares.")
        if breakout_pullback:
            reasons.append(breakout_pullback)
    else:
        reasons.append("Not currently a clean pullback-to-trend entry for adding core shares.")
    strategies.append({"key": "long_shares", "name": "Buy shares (long-term hold)", "applies": bool(long_term_fit), "rationale": reasons})

    # 4. LEAP call (long-dated)
    leap_fit = (
        pct_from_high is not None
        and pct_from_high <= -15
        and bull_score >= bear_score
        and trend_state != "trend down"
    )
    reasons = []
    if pct_from_high is not None:
        reasons.append(f"Trading {abs(pct_from_high):.1f}% below its 52-week high")
    if bull_score >= bear_score and price_action.get("notes"):
        reasons.append("recent bars lean constructive rather than accelerating lower")
    if leap_fit:
        reasons.append("A setup some use for a longer-dated (9-18mo) LEAP call for leveraged upside if the longer-term trend resumes, paying less weekly time-decay than a short-dated option.")
    else:
        reasons = reasons or ["Not meaningfully off its highs, or momentum still leans lower — less of a 'cheap and basing' LEAP setup."]
    strategies.append({"key": "leap_call", "name": "LEAP call (long-dated)", "applies": bool(leap_fit), "rationale": reasons})

    # 5. Cash-secured put near support
    put_fit = (
        pct_from_low is not None
        and pct_from_low <= 15
        and is_valid_number(rsi)
        and rsi <= 45
        and bear_score <= bull_score + 1
    )
    reasons = []
    if pct_from_low is not None:
        reasons.append(f"Only {pct_from_low:.1f}% above its 52-week low")
    if is_valid_number(rsi):
        reasons.append(f"RSI {rsi:.0f} suggests it's stretched to the downside rather than accelerating lower")
    if put_fit:
        reasons.append("Some traders sell a cash-secured put near a support level like this to collect premium — it sets an effective lower buy price if assigned, or keeps the premium if price holds.")
    else:
        reasons = reasons or ["Not currently trading near a 52-week-low support level with signs of stabilizing."]
    strategies.append({"key": "cash_secured_put", "name": "Cash-secured put (support level)", "applies": bool(put_fit), "rationale": reasons})

    return strategies
