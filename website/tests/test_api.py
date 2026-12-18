import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

from app import config, main


def fake_history():
    index = pd.date_range("2024-01-01", periods=60, freq="B")
    close = pd.Series(range(100, 160), index=index, dtype=float)
    return pd.DataFrame(
        {"open": close - 0.5, "high": close + 1, "low": close - 1, "close": close, "volume": 1_000_000.0},
        index=index,
    )


FAKE_SNAP = {
    "symbol": "AAPL",
    "ticker": "AAPL",
    "close": 150.0,
    "change_pct": 1.2,
    "sma20": 145.0,
    "sma50": 140.0,
    "sma200": 130.0,
    "ema20": 146.0,
    "rsi14": 58.0,
    "atr_pct": 2.0,
    "relative_volume": 1.1,
    "return_20d": 3.0,
    "return_ytd": 10.0,
    "price_action": {
        "notes": ["strong bull close near the high"],
        "bull_score": 2,
        "bear_score": 0,
        "always_in": "long",
        "trend_state": "trend up",
        "swing_structure": "higher highs & higher lows (bull swing structure)",
        "brooks_notes": ["trend read: trend up"],
        "breakout_pullback": None,
        "wedge_warning": None,
        "double_pattern": None,
        "spike_and_channel": None,
        "measured_move_target": None,
    },
    "history": fake_history(),
    "high_20": 155.0,
    "low_20": 140.0,
    "high_50": 150.0,
    "distance_to_20d_high": 2.0,
    "pullback_to_ema20_pct": 1.0,
    "stoch_k": 60.0,
    "stoch_d": 55.0,
    "adx": 22.0,
    "plus_di": 25.0,
    "minus_di": 15.0,
    "bb_pct_b": 0.7,
    "bb_bandwidth": 0.1,
    "bb_upper": 155.0,
    "bb_lower": 135.0,
    "obv_trend": "rising",
    "relative_strength_vs_spy": 1.0,
    "relative_strength_trend_pct": 0.5,
    "pivots": {"pivot": 150.0, "r1": 152.0, "r2": 155.0, "s1": 148.0, "s2": 145.0},
    "fibonacci": {"fib_236": 148.0, "fib_382": 146.0, "fib_500": 144.0, "fib_618": 142.0, "fib_786": 140.0, "swing_high": 155.0, "swing_low": 130.0},
    "gap": {"present": False, "gap_pct": 0.1},
}

FAKE_FUNDAMENTALS = {
    "sector": "Technology",
    "industry": "Consumer Electronics",
    "market_cap": 2_500_000_000_000,
    "beta": 1.2,
    "pe": 28.0,
    "dividend_yield": 0.5,
    "earnings_date": "2026-01-30",
    "fifty_two_week_high": 200.0,
    "fifty_two_week_low": 120.0,
}


class ApiSmokeTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = TemporaryDirectory()
        tmp_path = Path(self.tmpdir.name)
        self.config_patches = [
            patch.object(config, "WATCHLIST_CSV", tmp_path / "watchlist.csv"),
            patch.object(config, "HOLDINGS_CSV", tmp_path / "holdings.csv"),
            patch.object(config, "NOTES_DIR", tmp_path / "notes"),
            patch.object(config, "PLAYBOOK_JSONL", tmp_path / "notes" / "playbook.jsonl"),
            patch.object(config, "SCAN_HISTORY_DIR", tmp_path / "scan_history"),
            patch.object(config, "PAPER_PORTFOLIO_JSON", tmp_path / "paper_trading" / "portfolio.json"),
            patch.object(config, "PAPER_TRADES_JSONL", tmp_path / "paper_trading" / "trades.jsonl"),
            patch.object(config, "PAPER_EQUITY_JSONL", tmp_path / "paper_trading" / "equity.jsonl"),
        ]
        for p in self.config_patches:
            p.start()
        (tmp_path / "notes").mkdir(parents=True, exist_ok=True)
        (tmp_path / "scan_history").mkdir(parents=True, exist_ok=True)
        (tmp_path / "paper_trading").mkdir(parents=True, exist_ok=True)

        self.data_patches = [
            patch("app.main.get_price_snapshot", return_value=FAKE_SNAP),
            patch("app.main.fetch_fundamentals", return_value=FAKE_FUNDAMENTALS),
            patch("app.main.fetch_news", return_value=[]),
            patch("app.main.get_market_context", return_value={}),
            patch("app.main.rank_sectors", return_value=[]),
            patch(
                "app.main.build_watchlist_scan",
                return_value=[
                    {
                        "symbol": "AAPL",
                        "score": 12,
                        "setup": "A-watch",
                        "reasons": ["above 200D trend"],
                        "news": [],
                        "news_summary": "No trusted 24h news",
                        "tags": [],
                        "strategy_fits": [],
                        "sector": "Technology",
                        "close": 150.0,
                        "change_pct": 1.2,
                        "relative_volume": 1.1,
                        "rsi14": 58.0,
                        "stoch_k": 60.0,
                        "adx": 22.0,
                        "return_20d": 3.0,
                        "distance_to_20d_high": 2.0,
                        "pullback_to_ema20_pct": 1.0,
                    }
                ],
            ),
            patch("app.main.build_performance_rows", return_value=[{"symbol": "AAPL", "close": 150.0, "1D": 1.2, "5D": 2.0, "1M": 3.0, "3M": 5.0, "YTD": 10.0, "trend": "Bull", "price_action": ""}]),
            patch("app.main.build_fundamental_rows", return_value=[{"symbol": "AAPL", "setup": "A-watch", "score": 12, "sector": "Technology", "industry": "Consumer Electronics", "market_cap": 2_500_000_000_000, "trailing_pe": 28.0, "beta": 1.2, "earnings_date": "2026-01-30", "news_count": 0, "technical_read": "trend up"}]),
        ]
        for p in self.data_patches:
            p.start()

        self.client = TestClient(main.app)
        self.client.post("/api/watchlist/add", data={"symbol": "AAPL", "notes": "", "tags": "Software"})
        self.client.post("/api/holdings/add", data={"symbol": "AAPL", "notes": "", "tags": ""})

    def tearDown(self):
        for p in self.data_patches:
            p.stop()
        for p in self.config_patches:
            p.stop()
        self.tmpdir.cleanup()

    def test_candidates_page_loads(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Long Swing Candidates", response.text)

    def test_market_pulse_page_loads(self):
        response = self.client.get("/market-pulse")
        self.assertEqual(response.status_code, 200)

    def test_holdings_page_loads(self):
        response = self.client.get("/holdings")
        self.assertEqual(response.status_code, 200)
        self.assertIn("AAPL", response.text)

    def test_deep_dive_page_loads(self):
        response = self.client.get("/deep-dive/AAPL")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Strategy ideas at this price", response.text)

    def test_watchlist_manager_page_loads(self):
        response = self.client.get("/watchlist")
        self.assertEqual(response.status_code, 200)
        self.assertIn("AAPL", response.text)

    def test_markets_page_loads_with_all_panels(self):
        response = self.client.get("/markets")
        self.assertEqual(response.status_code, 200)
        self.assertIn("chart-BTC", response.text)
        self.assertIn("chart-SPX", response.text)
        self.assertIn("chart-QQQ", response.text)

    def test_playbook_page_loads_and_accepts_entry(self):
        response = self.client.post("/api/playbook/add", data={"text": "Watching for a pullback", "symbol": "AAPL"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        page = self.client.get("/playbook")
        self.assertIn("Watching for a pullback", page.text)

    def test_scan_history_page_loads(self):
        response = self.client.get("/scan-history")
        self.assertEqual(response.status_code, 200)

    def test_scan_history_saved_scan_view_loads(self):
        saved = main.storage.save_scan_history(
            [
                {
                    "symbol": "AAPL",
                    "setup": "A-watch",
                    "score": 12,
                    "close": 150.0,
                    "change_pct": 1.2,
                }
            ],
            label="test",
        )
        response = self.client.get(f"/scan-history?scan={saved.name}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("AAPL", response.text)

    def test_watchlist_add_rejects_unresolvable_symbol(self):
        with patch("app.main.get_price_snapshot", return_value={}):
            response = self.client.post("/api/watchlist/add", data={"symbol": "ZZZZZ"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])

    def test_notes_save_and_reflect_on_holdings(self):
        response = self.client.post(
            "/api/notes/AAPL",
            data={"thesis": "Long-term AI winner", "earnings_notes": "beat and raised guidance", "news_notes": ""},
        )
        self.assertEqual(response.status_code, 200)
        page = self.client.get("/holdings?symbol=AAPL")
        self.assertIn("Long-term AI winner", page.text)

    def test_watchlist_tags_endpoint(self):
        response = self.client.post("/api/watchlist/tags", data={"symbol": "AAPL", "tags": "Software, AI"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        aapl = next(item for item in body["watchlist"] if item["symbol"] == "AAPL")
        self.assertEqual(aapl["tags"], ["Software", "AI"])

    def test_paper_trading_page_loads(self):
        response = self.client.get("/paper-trading")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Paper Trading", response.text)
        self.assertIn("$500", response.text)

    def test_paper_trading_run_then_reset(self):
        with patch("app.paper_trading.build_watchlist_scan", return_value=[]), patch(
            "app.paper_trading.get_price_snapshot", return_value=FAKE_SNAP
        ):
            run_response = self.client.post("/api/paper-trading/run")
        self.assertEqual(run_response.status_code, 200)
        self.assertTrue(run_response.json()["ran"])

        page = self.client.get("/paper-trading")
        self.assertIn("Already ran today", page.text)
        self.assertIn('id="run-btn" disabled', page.text)

        reset_response = self.client.post("/api/paper-trading/reset")
        self.assertEqual(reset_response.status_code, 200)
        self.assertTrue(reset_response.json()["ok"])

        page_after_reset = self.client.get("/paper-trading")
        self.assertNotIn('id="run-btn" disabled', page_after_reset.text)
        self.assertIn("Run today", page_after_reset.text)


if __name__ == "__main__":
    unittest.main()
