import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd

import dashboard_app


class DashboardAppYahooChartTests(unittest.TestCase):
    def test_download_history_parses_chart_payload(self):
        payload = {
            "chart": {
                "result": [
                    {
                        "timestamp": [1719792000, 1719878400],
                        "indicators": {
                            "quote": [
                                {
                                    "open": [100.0, 101.0],
                                    "high": [105.0, 106.0],
                                    "low": [99.0, 100.0],
                                    "close": [103.0, 104.0],
                                    "volume": [1000, 1100],
                                }
                            ]
                        },
                    }
                ]
            }
        }

        with patch.object(dashboard_app, "fetch_json", return_value=payload):
            hist = dashboard_app.download_history("AAPL")

        self.assertIsInstance(hist, pd.DataFrame)
        self.assertEqual(hist.shape[0], 2)
        self.assertEqual(hist.loc[hist.index[0], "close"], 103.0)
        self.assertEqual(hist.loc[hist.index[1], "close"], 104.0)

    def test_score_swing_candidate_uses_price_action_and_trend(self):
        snap = {
            "close": 110.0,
            "sma20": 105.0,
            "sma50": 100.0,
            "sma200": 90.0,
            "rsi14": 61.0,
            "relative_volume": 1.4,
            "distance_to_20d_high": 1.5,
            "pullback_to_ema20_pct": 2.0,
            "macd_hist": 0.8,
            "price_action": {
                "bull_score": 3,
                "bear_score": 0,
                "notes": ["strong bull close near the high", "2 consecutive bull bars"],
            },
        }

        score, reasons, setup = dashboard_app.score_swing_candidate(snap, {}, [])

        self.assertGreaterEqual(score, 9)
        self.assertEqual(setup, "A-watch")
        self.assertIn("strong bull close near the high", reasons)

    def test_export_html_report_formats_missing_rsi(self):
        with TemporaryDirectory() as tmpdir, self.subTest("missing rsi does not crash html export"):
            report_path = dashboard_app.export_html_report(
                [{"symbol": "MSFT", "change_pct": 1.2, "rsi14": float("nan"), "setup": "B-watch", "reasons": ["trend"]}],
                "test",
                output_dir=tmpdir,
            )

            html = report_path.read_text(encoding="utf-8")
            self.assertIn("<td>n/a</td>", html)


if __name__ == "__main__":
    unittest.main()
