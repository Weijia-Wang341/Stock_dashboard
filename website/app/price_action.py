"""Al Brooks-inspired price-action reads on daily OHLC bars.

These are heuristic, rule-based pattern reads (trend vs. trading range, swing structure,
spike-and-channel, wedge/climax exhaustion, micro double tops/bottoms, breakout-pullback
quality, and a simple measured-move projection) meant to support a discretionary daily
review, not to trade automatically.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from .indicators import compute_atr


def find_swings(hist: pd.DataFrame, order: int = 3) -> pd.DataFrame:
    highs = hist["high"]
    lows = hist["low"]
    is_swing_high = [False] * len(hist)
    is_swing_low = [False] * len(hist)
    n = len(hist)
    for i in range(order, n - order):
        window_high = highs.iloc[i - order : i + order + 1]
        window_low = lows.iloc[i - order : i + order + 1]
        if highs.iloc[i] >= window_high.max():
            is_swing_high[i] = True
        if lows.iloc[i] <= window_low.min():
            is_swing_low[i] = True
    return pd.DataFrame({"swing_high": is_swing_high, "swing_low": is_swing_low}, index=hist.index)


def analyze_single_bar(hist: pd.DataFrame) -> dict[str, Any]:
    """The original single-bar read: bull/bear close strength, breakout, inside/outside bars."""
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

    notes: list[str] = []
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


def classify_trend_vs_range(hist: pd.DataFrame, atr: pd.Series) -> str:
    if len(hist) < 25 or atr.empty or pd.isna(atr.iloc[-1]) or atr.iloc[-1] == 0:
        return "not enough data"
    ema20 = hist["close"].ewm(span=20, adjust=False).mean()
    slope = (ema20.iloc[-1] - ema20.iloc[-10]) / atr.iloc[-1]
    if slope > 1.5:
        return "trend up"
    if slope < -1.5:
        return "trend down"
    return "trading range"


def always_in_direction(hist: pd.DataFrame, swings: pd.DataFrame) -> str:
    if len(hist) < 25:
        return "neutral"
    close = float(hist["close"].iloc[-1])
    ema20 = float(hist["close"].ewm(span=20, adjust=False).mean().iloc[-1])
    low_points = hist.loc[swings["swing_low"]].tail(2)
    high_points = hist.loc[swings["swing_high"]].tail(2)

    rising_lows = len(low_points) == 2 and float(low_points["low"].iloc[1]) > float(low_points["low"].iloc[0])
    falling_highs = len(high_points) == 2 and float(high_points["high"].iloc[1]) < float(high_points["high"].iloc[0])

    if close > ema20 and rising_lows:
        return "long"
    if close < ema20 and falling_highs:
        return "short"
    return "neutral"


def describe_swing_structure(swings: pd.DataFrame, hist: pd.DataFrame) -> str:
    highs = hist.loc[swings["swing_high"], "high"].tail(3)
    lows = hist.loc[swings["swing_low"], "low"].tail(3)
    if len(highs) >= 2 and len(lows) >= 2 and highs.is_monotonic_increasing and lows.is_monotonic_increasing:
        return "higher highs & higher lows (bull swing structure)"
    if len(highs) >= 2 and len(lows) >= 2 and highs.is_monotonic_decreasing and lows.is_monotonic_decreasing:
        return "lower highs & lower lows (bear swing structure)"
    return "mixed / no clear swing structure"


def detect_spike_and_channel(hist: pd.DataFrame, atr: pd.Series) -> str | None:
    if len(hist) < 20 or atr.empty or pd.isna(atr.iloc[-1]) or atr.iloc[-1] == 0:
        return None
    lookback = hist.tail(15)
    ranges = lookback["high"] - lookback["low"]
    spike_idx = ranges.idxmax()
    spike_range = float(ranges.loc[spike_idx])
    if spike_range < 1.5 * atr.iloc[-1]:
        return None
    spike_pos = lookback.index.get_loc(spike_idx)
    after = lookback.iloc[spike_pos + 1 :]
    if len(after) < 2:
        return None
    spike_bar = lookback.loc[spike_idx]
    spike_bullish = spike_bar["close"] > spike_bar["open"]
    after_ranges = (after["high"] - after["low"]).mean()
    net_move = float(after["close"].iloc[-1] - after["close"].iloc[0])
    channeling = after_ranges < spike_range * 0.7
    continuing = (net_move > 0) == spike_bullish and abs(net_move) > 0
    if channeling and continuing:
        direction = "bullish" if spike_bullish else "bearish"
        return f"{direction} spike-and-channel: sharp move then a tighter-range drift continuing the same way"
    return None


def detect_wedge_climax(swings: pd.DataFrame, hist: pd.DataFrame) -> str | None:
    highs = hist.loc[swings["swing_high"]].tail(3)
    lows = hist.loc[swings["swing_low"]].tail(3)
    if len(highs) == 3 and highs["high"].is_monotonic_increasing:
        gains = highs["high"].diff().dropna()
        if len(gains) == 2 and gains.iloc[1] < gains.iloc[0]:
            return "possible three-push bullish wedge/climax: each push up is weaker, watch for a reversal or deeper pullback"
    if len(lows) == 3 and lows["low"].is_monotonic_decreasing:
        drops = lows["low"].diff().dropna()
        if len(drops) == 2 and abs(drops.iloc[1]) < abs(drops.iloc[0]):
            return "possible three-push bearish wedge/climax: each push down is weaker, watch for a reversal or bounce"
    return None


def detect_double_pattern(swings: pd.DataFrame, hist: pd.DataFrame) -> str | None:
    highs = hist.loc[swings["swing_high"]].tail(2)
    lows = hist.loc[swings["swing_low"]].tail(2)
    if len(highs) == 2:
        h1, h2 = float(highs["high"].iloc[0]), float(highs["high"].iloc[1])
        if h1 and abs(h2 - h1) / h1 <= 0.006:
            return "micro double top near recent resistance: second push failed to make real progress above the first"
    if len(lows) == 2:
        l1, l2 = float(lows["low"].iloc[0]), float(lows["low"].iloc[1])
        if l1 and abs(l2 - l1) / l1 <= 0.006:
            return "micro double bottom near recent support: second push failed to break meaningfully below the first"
    return None


def breakout_pullback_quality(hist: pd.DataFrame) -> str | None:
    if len(hist) < 25:
        return None
    ema20 = hist["close"].ewm(span=20, adjust=False).mean()
    high_20 = hist["high"].rolling(20).max()
    close = hist["close"]
    lookback = hist.tail(15)
    broke_out = (lookback["high"].iloc[:-3] > high_20.shift(1).reindex(lookback.index).iloc[:-3]).any()
    if not broke_out:
        return None
    latest_close = float(close.iloc[-1])
    latest_ema20 = float(ema20.iloc[-1])
    if latest_ema20 == 0:
        return None
    distance_pct = ((latest_close / latest_ema20) - 1.0) * 100
    if -1.5 <= distance_pct <= 3.0 and latest_close > latest_ema20 * 0.985:
        return "first pullback to the 20D EMA after a recent breakout — classic Brooks high-probability entry read"
    return None


def measured_move_target(hist: pd.DataFrame, swings: pd.DataFrame, always_in: str) -> float | None:
    if always_in == "neutral" or len(hist) < 25:
        return None
    highs = hist.loc[swings["swing_high"]]
    lows = hist.loc[swings["swing_low"]]
    if highs.empty or lows.empty:
        return None
    latest_close = float(hist["close"].iloc[-1])
    if always_in == "long":
        last_low = float(lows["low"].iloc[-1])
        last_high = float(highs["high"].iloc[-1]) if highs.index[-1] > lows.index[-1] else None
        if last_high is None:
            return None
        leg_size = last_high - last_low
        if leg_size <= 0:
            return None
        return latest_close + leg_size
    if always_in == "short":
        last_high = float(highs["high"].iloc[-1])
        last_low = float(lows["low"].iloc[-1]) if lows.index[-1] > highs.index[-1] else None
        if last_low is None:
            return None
        leg_size = last_high - last_low
        if leg_size <= 0:
            return None
        return latest_close - leg_size
    return None


def analyze_price_action(hist: pd.DataFrame) -> dict[str, Any]:
    if len(hist) < 25:
        return {
            "notes": ["not enough bars for price-action read"],
            "bull_score": 0,
            "bear_score": 0,
            "close_location": 0.5,
            "trend_state": "not enough data",
            "always_in": "neutral",
            "swing_structure": "not enough data",
            "spike_and_channel": None,
            "wedge_warning": None,
            "double_pattern": None,
            "breakout_pullback": None,
            "measured_move_target": None,
            "brooks_notes": [],
        }

    single_bar = analyze_single_bar(hist)
    atr = compute_atr(hist)
    swings = find_swings(hist, order=3)

    trend_state = classify_trend_vs_range(hist, atr)
    always_in = always_in_direction(hist, swings)
    swing_structure = describe_swing_structure(swings, hist)
    spike_and_channel = detect_spike_and_channel(hist, atr)
    wedge_warning = detect_wedge_climax(swings, hist)
    double_pattern = detect_double_pattern(swings, hist)
    breakout_pullback = breakout_pullback_quality(hist)
    target = measured_move_target(hist, swings, always_in)

    brooks_notes = [f"trend read: {trend_state}", f"always-in: {always_in}", f"swing structure: {swing_structure}"]
    for extra in (spike_and_channel, wedge_warning, double_pattern, breakout_pullback):
        if extra:
            brooks_notes.append(extra)
    if target is not None:
        brooks_notes.append(f"measured-move projection: {target:,.2f}")

    return {
        **single_bar,
        "trend_state": trend_state,
        "always_in": always_in,
        "swing_structure": swing_structure,
        "spike_and_channel": spike_and_channel,
        "wedge_warning": wedge_warning,
        "double_pattern": double_pattern,
        "breakout_pullback": breakout_pullback,
        "measured_move_target": target,
        "brooks_notes": brooks_notes,
    }
