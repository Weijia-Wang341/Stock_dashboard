from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .data_sources import download_history, get_ticker_for_symbol
from .indicators import compute_atr, compute_rsi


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
