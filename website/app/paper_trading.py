"""A fake, local-only paper-trading simulator — no real money, no real broker.

Starts with a fixed cash balance and, once per day, decides to buy/hold/sell using the same
rule-based signals as the rest of the app (`score_swing_candidate` for new entries,
`rate_position` for exits). It's swing-trading, not day-trading: a rating-based sell only
fires after a position has been held a minimum number of days (a stop-loss can still fire on
day one — that's risk control, not a frequency decision). Every trade executes at that day's
close price, since this is meant to be run once a day, not intraday.

This exists to test the app's own signals against real (paper) outcomes — it is not
investment advice, and nothing here places a real order.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from . import config, storage
from .data_sources import get_price_snapshot, is_valid_number
from .position_rating import rate_position
from .scan import build_watchlist_scan


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _init_portfolio() -> dict[str, Any]:
    return {
        "starting_cash": config.PAPER_STARTING_CASH,
        "cash": config.PAPER_STARTING_CASH,
        "positions": [],
        "last_run_date": None,
        "benchmark_start_price": None,
        "benchmark_start_date": None,
        "created_at": _now_iso(),
    }


def load_portfolio() -> dict[str, Any]:
    if config.PAPER_PORTFOLIO_JSON.exists():
        try:
            return json.loads(config.PAPER_PORTFOLIO_JSON.read_text(encoding="utf-8"))
        except Exception:
            pass
    state = _init_portfolio()
    save_portfolio(state)
    return state


def save_portfolio(state: dict[str, Any]) -> None:
    config.PAPER_PORTFOLIO_JSON.write_text(json.dumps(state, indent=2), encoding="utf-8")


def reset_portfolio() -> dict[str, Any]:
    """Wipe the simulation and start over from the starting cash. Archives the old trade/
    equity logs (timestamped) instead of deleting them outright."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    for path in (config.PAPER_TRADES_JSONL, config.PAPER_EQUITY_JSONL):
        if path.exists() and path.stat().st_size > 0:
            path.rename(path.with_name(f"{path.stem}_archived_{ts}{path.suffix}"))
    state = _init_portfolio()
    save_portfolio(state)
    return state


def append_trade(entry: dict[str, Any]) -> None:
    with config.PAPER_TRADES_JSONL.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def load_trades(limit: int = 200) -> list[dict[str, Any]]:
    if not config.PAPER_TRADES_JSONL.exists():
        return []
    trades = []
    with config.PAPER_TRADES_JSONL.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                trades.append(json.loads(line))
            except Exception:
                continue
    trades.sort(key=lambda t: t.get("timestamp", ""), reverse=True)
    return trades[:limit]


def append_equity_point(point: dict[str, Any]) -> None:
    with config.PAPER_EQUITY_JSONL.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(point) + "\n")


def load_equity_curve() -> list[dict[str, Any]]:
    if not config.PAPER_EQUITY_JSONL.exists():
        return []
    points = []
    with config.PAPER_EQUITY_JSONL.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                points.append(json.loads(line))
            except Exception:
                continue
    points.sort(key=lambda p: p.get("date", ""))
    return points


def mark_to_market(state: dict[str, Any]) -> dict[str, Any]:
    """Current value of every open position, plus total equity (cash + positions)."""
    today = date.today()
    positions_out = []
    positions_value = 0.0
    for pos in state["positions"]:
        snap = get_price_snapshot(pos["symbol"])
        current_price = snap.get("close") if snap else None
        price_for_value = current_price if is_valid_number(current_price) else pos["entry_price"]
        market_value = price_for_value * pos["shares"]
        positions_value += market_value
        unrealized_pnl_pct = (
            ((current_price / pos["entry_price"]) - 1.0) * 100
            if is_valid_number(current_price) and pos["entry_price"]
            else None
        )
        hold_days = (today - date.fromisoformat(pos["entry_date"])).days
        rating = rate_position(snap) if snap else None
        positions_out.append(
            {
                **pos,
                "current_price": current_price,
                "market_value": market_value,
                "unrealized_pnl_pct": unrealized_pnl_pct,
                "hold_days": hold_days,
                "current_rating": rating["rating"] if rating else "n/a",
            }
        )
    return {
        "positions": positions_out,
        "positions_value": positions_value,
        "total_equity": state["cash"] + positions_value,
    }


def get_portfolio_summary() -> dict[str, Any]:
    """Everything the Paper Trading page needs: current state, marked-to-market positions,
    returns, and a benchmark ($-equivalent invested in SPY on day one) for comparison."""
    state = load_portfolio()
    mtm = mark_to_market(state)
    total_return_pct = ((mtm["total_equity"] / state["starting_cash"]) - 1.0) * 100

    benchmark_equity = None
    benchmark_return_pct = None
    if state.get("benchmark_start_price"):
        spy_snap = get_price_snapshot(config.BENCHMARK_SYMBOL)
        if spy_snap and is_valid_number(spy_snap.get("close")):
            benchmark_equity = state["starting_cash"] * (spy_snap["close"] / state["benchmark_start_price"])
            benchmark_return_pct = ((benchmark_equity / state["starting_cash"]) - 1.0) * 100

    today = date.today().isoformat()
    return {
        "state": state,
        "positions": mtm["positions"],
        "cash": state["cash"],
        "positions_value": mtm["positions_value"],
        "total_equity": mtm["total_equity"],
        "total_return_pct": total_return_pct,
        "benchmark_equity": benchmark_equity,
        "benchmark_return_pct": benchmark_return_pct,
        "already_ran_today": state.get("last_run_date") == today,
        "open_slots": config.PAPER_MAX_POSITIONS - len(state["positions"]),
    }


def run_daily_cycle(force: bool = False) -> dict[str, Any]:
    """The whole decide-and-act loop. Meant to run at most once per calendar day — call with
    force=True to override that guard (e.g. for testing)."""
    state = load_portfolio()
    today = date.today().isoformat()

    if not force and state.get("last_run_date") == today:
        return {"ran": False, "reason": f"Already ran today ({today}).", "decisions": []}

    decisions: list[str] = []

    # --- 1. Exits on existing positions, using today's close ---
    remaining_positions = []
    for pos in state["positions"]:
        snap = get_price_snapshot(pos["symbol"])
        if not snap or not is_valid_number(snap.get("close")):
            remaining_positions.append(pos)  # no fresh data this cycle — hold as-is
            continue

        close = snap["close"]
        entry_price = pos["entry_price"]
        pnl_pct = ((close / entry_price) - 1.0) * 100 if entry_price else 0.0
        hold_days = (date.today() - date.fromisoformat(pos["entry_date"])).days

        sell_reason = None
        if pnl_pct <= config.PAPER_STOP_LOSS_PCT:
            sell_reason = f"hard stop-loss hit ({pnl_pct:+.1f}%)"
        elif hold_days >= config.PAPER_MIN_HOLD_DAYS:
            rating = rate_position(snap)
            if rating["rating"] in config.PAPER_EXIT_RATINGS:
                sell_reason = f"rating flipped to {rating['rating']} — {rating['summary']}"

        if sell_reason:
            proceeds = pos["shares"] * close
            state["cash"] += proceeds
            append_trade(
                {
                    "date": today,
                    "timestamp": _now_iso(),
                    "action": "sell",
                    "symbol": pos["symbol"],
                    "shares": pos["shares"],
                    "price": close,
                    "value": proceeds,
                    "reason": sell_reason,
                    "cash_after": state["cash"],
                    "pnl_pct": pnl_pct,
                    "hold_days": hold_days,
                }
            )
            decisions.append(f"SOLD {pos['symbol']} ({pnl_pct:+.1f}%, held {hold_days}d) — {sell_reason}")
        else:
            remaining_positions.append(pos)

    state["positions"] = remaining_positions

    # --- 2. New entries, if there's room and cash ---
    slots = config.PAPER_MAX_POSITIONS - len(state["positions"])
    if slots > 0 and state["cash"] > config.PAPER_MIN_TRADE_USD:
        held_symbols = {pos["symbol"] for pos in state["positions"]}
        watchlist = storage.watchlist_symbols()
        scan_rows = build_watchlist_scan(watchlist)
        candidates = sorted(
            (
                row
                for row in scan_rows
                if row["symbol"] not in held_symbols and row["setup"] in config.PAPER_ENTRY_SETUPS and is_valid_number(row.get("close"))
            ),
            key=lambda row: -row["score"],
        )

        approx_equity = state["cash"] + sum(pos["shares"] * pos["entry_price"] for pos in state["positions"])
        cash_buffer = approx_equity * config.PAPER_MIN_CASH_BUFFER_PCT

        for candidate in candidates[:slots]:
            available_cash = state["cash"] - cash_buffer
            if available_cash < config.PAPER_MIN_TRADE_USD:
                break
            position_size = min(approx_equity * config.PAPER_MAX_POSITION_PCT, available_cash)
            if position_size < config.PAPER_MIN_TRADE_USD:
                continue

            price = candidate["close"]
            shares = position_size / price
            state["cash"] -= position_size
            entry_reason = f"{candidate['setup']} (score {candidate['score']}): " + "; ".join(candidate.get("reasons", [])[:2])
            state["positions"].append(
                {
                    "symbol": candidate["symbol"],
                    "shares": shares,
                    "entry_price": price,
                    "entry_date": today,
                    "entry_reason": entry_reason,
                }
            )
            append_trade(
                {
                    "date": today,
                    "timestamp": _now_iso(),
                    "action": "buy",
                    "symbol": candidate["symbol"],
                    "shares": shares,
                    "price": price,
                    "value": position_size,
                    "reason": entry_reason,
                    "cash_after": state["cash"],
                    "pnl_pct": None,
                    "hold_days": None,
                }
            )
            decisions.append(f"BOUGHT {candidate['symbol']} — {entry_reason}")

    # --- 3. Benchmark reference (first run only) ---
    if state.get("benchmark_start_price") is None:
        spy_snap = get_price_snapshot(config.BENCHMARK_SYMBOL)
        if spy_snap and is_valid_number(spy_snap.get("close")):
            state["benchmark_start_price"] = spy_snap["close"]
            state["benchmark_start_date"] = today

    # --- 4. Mark to market, log equity, persist ---
    mtm = mark_to_market(state)
    benchmark_equity = None
    if state.get("benchmark_start_price"):
        spy_snap = get_price_snapshot(config.BENCHMARK_SYMBOL)
        if spy_snap and is_valid_number(spy_snap.get("close")):
            benchmark_equity = state["starting_cash"] * (spy_snap["close"] / state["benchmark_start_price"])

    append_equity_point(
        {
            "date": today,
            "equity": mtm["total_equity"],
            "cash": state["cash"],
            "positions_value": mtm["positions_value"],
            "benchmark_equity": benchmark_equity,
        }
    )

    state["last_run_date"] = today
    save_portfolio(state)

    if not decisions:
        decisions.append("No changes today — existing positions held, no new qualifying entries.")

    return {"ran": True, "date": today, "decisions": decisions}
