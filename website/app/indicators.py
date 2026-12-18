"""Technical indicator math: trend/momentum/volatility basics plus the extras beyond
moving averages, volume, and RSI (Bollinger, Stochastic, ADX, OBV, relative strength,
pivots, Fibonacci retracement, gap detection)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_rsi(series: pd.Series, window: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(window=window, min_periods=window).mean()
    avg_loss = loss.rolling(window=window, min_periods=window).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50)


def compute_macd(series: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    ema12 = series.ewm(span=12, adjust=False).mean()
    ema26 = series.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    histo = macd - signal
    return macd, signal, histo


def true_range(hist: pd.DataFrame) -> pd.Series:
    high_low = hist["high"] - hist["low"]
    high_close = (hist["high"] - hist["close"].shift()).abs()
    low_close = (hist["low"] - hist["close"].shift()).abs()
    return pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)


def compute_atr(hist: pd.DataFrame, window: int = 14) -> pd.Series:
    return true_range(hist).rolling(window=window, min_periods=window).mean()


def compute_bollinger_bands(series: pd.Series, window: int = 20, num_std: float = 2.0) -> dict[str, pd.Series]:
    mid = series.rolling(window=window, min_periods=window).mean()
    std = series.rolling(window=window, min_periods=window).std()
    upper = mid + num_std * std
    lower = mid - num_std * std
    band_width = (upper - lower) / mid.replace(0, np.nan)
    pct_b = (series - lower) / (upper - lower).replace(0, np.nan)
    return {"mid": mid, "upper": upper, "lower": lower, "bandwidth": band_width, "pct_b": pct_b}


def compute_stochastic(hist: pd.DataFrame, k_window: int = 14, d_window: int = 3) -> tuple[pd.Series, pd.Series]:
    low_min = hist["low"].rolling(window=k_window, min_periods=k_window).min()
    high_max = hist["high"].rolling(window=k_window, min_periods=k_window).max()
    percent_k = 100 * (hist["close"] - low_min) / (high_max - low_min).replace(0, np.nan)
    percent_d = percent_k.rolling(window=d_window, min_periods=d_window).mean()
    return percent_k, percent_d


def compute_adx(hist: pd.DataFrame, window: int = 14) -> dict[str, pd.Series]:
    up_move = hist["high"].diff()
    down_move = -hist["low"].diff()
    plus_dm = pd.Series(np.where((up_move > down_move) & (up_move > 0), up_move, 0.0), index=hist.index)
    minus_dm = pd.Series(np.where((down_move > up_move) & (down_move > 0), down_move, 0.0), index=hist.index)

    tr = true_range(hist)
    alpha = 1 / window
    smoothed_tr = tr.ewm(alpha=alpha, adjust=False).mean()
    smoothed_plus_dm = plus_dm.ewm(alpha=alpha, adjust=False).mean()
    smoothed_minus_dm = minus_dm.ewm(alpha=alpha, adjust=False).mean()

    plus_di = 100 * smoothed_plus_dm / smoothed_tr.replace(0, np.nan)
    minus_di = 100 * smoothed_minus_dm / smoothed_tr.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.ewm(alpha=alpha, adjust=False).mean()
    return {"adx": adx, "plus_di": plus_di, "minus_di": minus_di}


def compute_obv(hist: pd.DataFrame) -> pd.Series:
    direction = np.sign(hist["close"].diff().fillna(0))
    return (direction * hist["volume"].fillna(0)).cumsum()


def compute_relative_strength(series: pd.Series, benchmark: pd.Series) -> pd.Series:
    """Price-ratio relative-strength line (symbol / benchmark), aligned on shared dates."""
    aligned = pd.concat([series, benchmark], axis=1, join="inner")
    aligned.columns = ["symbol", "benchmark"]
    return aligned["symbol"] / aligned["benchmark"].replace(0, np.nan)


def compute_pivot_levels(hist: pd.DataFrame) -> dict[str, float] | None:
    """Classic floor-trader pivot points from the most recently completed bar."""
    if len(hist) < 2:
        return None
    prior = hist.iloc[-2]
    high, low, close = float(prior["high"]), float(prior["low"]), float(prior["close"])
    pivot = (high + low + close) / 3
    r1 = 2 * pivot - low
    s1 = 2 * pivot - high
    r2 = pivot + (high - low)
    s2 = pivot - (high - low)
    return {"pivot": pivot, "r1": r1, "r2": r2, "s1": s1, "s2": s2}


def compute_fibonacci_retracement(hist: pd.DataFrame, lookback: int = 60) -> dict[str, float] | None:
    """Fib retracement levels of the most recent swing high/low over `lookback` bars."""
    if len(hist) < lookback:
        return None
    window = hist.tail(lookback)
    swing_high = float(window["high"].max())
    swing_low = float(window["low"].min())
    span = swing_high - swing_low
    if span <= 0:
        return None
    levels = {}
    for pct in (0.236, 0.382, 0.5, 0.618, 0.786):
        levels[f"fib_{int(pct * 1000)}"] = swing_high - span * pct
    levels["swing_high"] = swing_high
    levels["swing_low"] = swing_low
    return levels


def detect_gap(hist: pd.DataFrame) -> dict[str, object] | None:
    """Gap between the latest bar's open and the prior close, plus whether it has filled."""
    if len(hist) < 2:
        return None
    latest = hist.iloc[-1]
    prior_close = float(hist.iloc[-2]["close"])
    open_price = float(latest["open"])
    gap_pct = ((open_price / prior_close) - 1.0) * 100 if prior_close else 0.0
    if abs(gap_pct) < 0.5:
        return {"present": False, "gap_pct": gap_pct}
    direction = "up" if gap_pct > 0 else "down"
    filled = (float(latest["low"]) <= prior_close) if gap_pct > 0 else (float(latest["high"]) >= prior_close)
    return {"present": True, "direction": direction, "gap_pct": gap_pct, "filled": filled}
