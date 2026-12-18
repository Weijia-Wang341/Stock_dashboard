import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import config, paper_trading as pt


def fake_row(symbol, score, setup, close, reasons=None):
    return {"symbol": symbol, "score": score, "setup": setup, "close": close, "reasons": reasons or ["strong setup"]}


def fake_snap(close, sma50=None, sma200=None, rsi14=55.0, macd_hist=0.5, always_in="long", trend_state="trend up", bull_score=2, bear_score=0, relative_strength_trend_pct=0.5):
    return {
        "close": close,
        "sma50": sma50 if sma50 is not None else close * 0.95,
        "sma200": sma200 if sma200 is not None else close * 0.9,
        "rsi14": rsi14,
        "macd_hist": macd_hist,
        "distance_to_20d_high": 10.0,
        "pullback_to_ema20_pct": 1.0,
        "relative_strength_trend_pct": relative_strength_trend_pct,
        "price_action": {
            "always_in": always_in,
            "trend_state": trend_state,
            "bull_score": bull_score,
            "bear_score": bear_score,
            "breakout_pullback": None,
            "notes": [],
        },
    }


class PaperTradingTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = TemporaryDirectory()
        tmp_path = Path(self.tmpdir.name)
        self.config_patches = [
            patch.object(config, "PAPER_PORTFOLIO_JSON", tmp_path / "portfolio.json"),
            patch.object(config, "PAPER_TRADES_JSONL", tmp_path / "trades.jsonl"),
            patch.object(config, "PAPER_EQUITY_JSONL", tmp_path / "equity.jsonl"),
            patch.object(config, "PAPER_STARTING_CASH", 500.0),
            patch.object(config, "PAPER_MAX_POSITIONS", 2),
            patch.object(config, "PAPER_MAX_POSITION_PCT", 0.5),
            patch.object(config, "PAPER_MIN_CASH_BUFFER_PCT", 0.05),
            patch.object(config, "PAPER_MIN_TRADE_USD", 5.0),
            patch.object(config, "PAPER_MIN_HOLD_DAYS", 3),
            patch.object(config, "PAPER_STOP_LOSS_PCT", -8.0),
        ]
        for p in self.config_patches:
            p.start()

    def tearDown(self):
        for p in self.config_patches:
            p.stop()
        self.tmpdir.cleanup()

    def test_fresh_portfolio_starts_at_starting_cash(self):
        state = pt.load_portfolio()
        self.assertEqual(state["cash"], 500.0)
        self.assertEqual(state["positions"], [])
        self.assertIsNone(state["last_run_date"])

    def test_run_buys_top_candidates_up_to_max_positions(self):
        candidates = [
            fake_row("AAA", 15, "A-watch", 100.0),
            fake_row("BBB", 12, "A-watch", 50.0),
            fake_row("CCC", 8, "B-watch", 20.0),
        ]
        with patch("app.paper_trading.build_watchlist_scan", return_value=candidates), patch(
            "app.paper_trading.get_price_snapshot", return_value={}
        ), patch("app.storage.watchlist_symbols", return_value=["AAA", "BBB", "CCC"]):
            result = pt.run_daily_cycle()

        self.assertTrue(result["ran"])
        state = pt.load_portfolio()
        self.assertEqual(len(state["positions"]), 2)  # PAPER_MAX_POSITIONS = 2
        bought_symbols = {p["symbol"] for p in state["positions"]}
        self.assertEqual(bought_symbols, {"AAA", "BBB"})  # highest score first
        self.assertLess(state["cash"], 500.0)
        self.assertGreaterEqual(state["cash"], 500.0 * config.PAPER_MIN_CASH_BUFFER_PCT - 1)

    def test_second_run_same_day_is_a_noop_without_force(self):
        with patch("app.paper_trading.build_watchlist_scan", return_value=[]), patch(
            "app.paper_trading.get_price_snapshot", return_value={}
        ), patch("app.storage.watchlist_symbols", return_value=[]):
            pt.run_daily_cycle()
            result = pt.run_daily_cycle()
        self.assertFalse(result["ran"])

    def test_stop_loss_sells_regardless_of_min_hold_days(self):
        from datetime import date

        state = pt.load_portfolio()
        # Entered TODAY — well inside the min-hold window — to prove the stop-loss overrides
        # the "swing, not day trade" hold-period guard rather than being gated by it.
        state["positions"] = [{"symbol": "ZZZ", "shares": 10.0, "entry_price": 100.0, "entry_date": date.today().isoformat(), "entry_reason": "test"}]
        state["cash"] = 0.0
        pt.save_portfolio(state)

        with patch("app.paper_trading.build_watchlist_scan", return_value=[]), patch(
            "app.paper_trading.get_price_snapshot", return_value=fake_snap(90.0)
        ), patch("app.storage.watchlist_symbols", return_value=[]):
            result = pt.run_daily_cycle()

        state_after = pt.load_portfolio()
        self.assertEqual(state_after["positions"], [])
        self.assertGreater(state_after["cash"], 0.0)
        self.assertTrue(any("stop-loss" in d for d in result["decisions"]))

    def test_bearish_rating_does_not_exit_before_min_hold_days(self):
        from datetime import date

        state = pt.load_portfolio()
        state["positions"] = [{"symbol": "ZZZ", "shares": 10.0, "entry_price": 100.0, "entry_date": date.today().isoformat(), "entry_reason": "test"}]
        state["cash"] = 0.0
        pt.save_portfolio(state)

        # Bearish enough to rate Sell/Trim, but NOT past the stop-loss, and held 0 days.
        bearish_snap = fake_snap(96.0, sma50=110.0, sma200=120.0, rsi14=35.0, macd_hist=-0.5, always_in="short", trend_state="trend down", bull_score=0, bear_score=2, relative_strength_trend_pct=-2.0)

        with patch("app.paper_trading.build_watchlist_scan", return_value=[]), patch(
            "app.paper_trading.get_price_snapshot", return_value=bearish_snap
        ), patch("app.storage.watchlist_symbols", return_value=[]):
            pt.run_daily_cycle()

        state_after = pt.load_portfolio()
        self.assertEqual(len(state_after["positions"]), 1)  # held, not sold — min hold days not met

    def test_bearish_rating_exits_after_min_hold_days(self):
        state = pt.load_portfolio()
        state["positions"] = [{"symbol": "ZZZ", "shares": 10.0, "entry_price": 100.0, "entry_date": "2020-01-01", "entry_reason": "test"}]
        state["cash"] = 0.0
        pt.save_portfolio(state)

        bearish_snap = fake_snap(96.0, sma50=110.0, sma200=120.0, rsi14=35.0, macd_hist=-0.5, always_in="short", trend_state="trend down", bull_score=0, bear_score=2, relative_strength_trend_pct=-2.0)

        with patch("app.paper_trading.build_watchlist_scan", return_value=[]), patch(
            "app.paper_trading.get_price_snapshot", return_value=bearish_snap
        ), patch("app.storage.watchlist_symbols", return_value=[]):
            result = pt.run_daily_cycle()

        state_after = pt.load_portfolio()
        self.assertEqual(state_after["positions"], [])
        self.assertTrue(any("SOLD ZZZ" in d for d in result["decisions"]))

    def test_reset_archives_trades_and_restores_starting_cash(self):
        pt.append_trade({"date": "2020-01-01", "timestamp": "x", "action": "buy", "symbol": "AAA", "shares": 1, "price": 1, "value": 1, "reason": "x", "cash_after": 1, "pnl_pct": None, "hold_days": None})
        state = pt.reset_portfolio()
        self.assertEqual(state["cash"], 500.0)
        self.assertEqual(state["positions"], [])
        self.assertFalse(config.PAPER_TRADES_JSONL.exists())  # archived, not present at original path
        archived = list(config.PAPER_TRADES_JSONL.parent.glob("trades_archived_*.jsonl"))
        self.assertEqual(len(archived), 1)

    def test_mark_to_market_computes_unrealized_pnl(self):
        state = pt.load_portfolio()
        state["positions"] = [{"symbol": "AAA", "shares": 2.0, "entry_price": 100.0, "entry_date": "2020-01-01", "entry_reason": "x"}]
        with patch("app.paper_trading.get_price_snapshot", return_value=fake_snap(110.0)):
            mtm = pt.mark_to_market(state)
        self.assertAlmostEqual(mtm["positions"][0]["unrealized_pnl_pct"], 10.0)
        self.assertAlmostEqual(mtm["positions_value"], 220.0)

    def test_portfolio_summary_includes_benchmark_when_available(self):
        state = pt.load_portfolio()
        state["benchmark_start_price"] = 400.0
        state["benchmark_start_date"] = "2020-01-01"
        pt.save_portfolio(state)
        with patch("app.paper_trading.get_price_snapshot", return_value={"close": 440.0}):
            summary = pt.get_portfolio_summary()
        self.assertAlmostEqual(summary["benchmark_return_pct"], 10.0)


if __name__ == "__main__":
    unittest.main()
