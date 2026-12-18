import unittest

import numpy as np
import pandas as pd

from app.price_action import analyze_price_action, find_swings


def make_uptrend_breakout(n=40):
    """A quiet base followed by a breakout bar closing near its high."""
    index = pd.date_range("2024-01-01", periods=n, freq="B")
    closes = np.full(n, 100.0)
    closes[-1] = 112.0
    highs = closes + 1.0
    highs[-1] = 113.0
    lows = closes - 1.0
    lows[-1] = 101.0
    opens = closes - 0.2
    opens[-1] = 101.5
    volume = np.full(n, 1_000_000.0)
    return pd.DataFrame({"open": opens, "high": highs, "low": lows, "close": closes, "volume": volume}, index=index)


class PriceActionTests(unittest.TestCase):
    def test_short_history_returns_placeholder(self):
        hist = make_uptrend_breakout(n=10)
        result = analyze_price_action(hist)
        self.assertEqual(result["trend_state"], "not enough data")
        self.assertEqual(result["bull_score"], 0)

    def test_breakout_bar_scores_bullish(self):
        hist = make_uptrend_breakout(n=40)
        result = analyze_price_action(hist)
        self.assertGreater(result["bull_score"], 0)
        self.assertIn("breakout above the prior 20-bar high", result["notes"])

    def test_find_swings_returns_boolean_frame(self):
        hist = make_uptrend_breakout(n=40)
        swings = find_swings(hist)
        self.assertEqual(set(swings.columns), {"swing_high", "swing_low"})
        self.assertEqual(len(swings), len(hist))

    def test_analyze_price_action_has_brooks_notes(self):
        hist = make_uptrend_breakout(n=40)
        result = analyze_price_action(hist)
        self.assertIn("brooks_notes", result)
        self.assertTrue(any("trend read" in note for note in result["brooks_notes"]))


if __name__ == "__main__":
    unittest.main()
