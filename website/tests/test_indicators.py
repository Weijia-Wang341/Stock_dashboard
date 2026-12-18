import unittest

import numpy as np
import pandas as pd

from app import indicators


def make_trending_hist(n=60, start=100.0, step=1.0, noise=0.0, seed=0):
    rng = np.random.default_rng(seed)
    closes = start + np.arange(n) * step + rng.normal(0, noise, n)
    highs = closes + 1.0
    lows = closes - 1.0
    opens = closes - 0.2
    volume = np.full(n, 1_000_000.0)
    index = pd.date_range("2024-01-01", periods=n, freq="B")
    return pd.DataFrame({"open": opens, "high": highs, "low": lows, "close": closes, "volume": volume}, index=index)


class IndicatorTests(unittest.TestCase):
    def test_rsi_uptrend_is_high(self):
        # Mostly-up with a few down days mixed in — a perfectly monotonic series has zero
        # average loss, which this RSI formula (by design, matching the original app) treats
        # as an undefined ratio and falls back to a neutral 50, not a "real" RSI read.
        hist = make_trending_hist(step=1.0)
        close = hist["close"].copy()
        close.iloc[-10] -= 3.0
        close.iloc[-5] -= 2.0
        hist["close"] = close
        rsi = indicators.compute_rsi(hist["close"])
        self.assertGreater(rsi.iloc[-1], 55)

    def test_macd_histogram_positive_in_uptrend(self):
        hist = make_trending_hist(step=1.0)
        _, _, histo = indicators.compute_macd(hist["close"])
        self.assertGreater(histo.iloc[-1], 0)

    def test_atr_is_positive(self):
        hist = make_trending_hist()
        atr = indicators.compute_atr(hist)
        self.assertGreater(atr.iloc[-1], 0)

    def test_bollinger_bands_bracket_price_in_flat_market(self):
        hist = make_trending_hist(step=0.0, noise=0.5)
        bands = indicators.compute_bollinger_bands(hist["close"])
        self.assertLess(bands["lower"].iloc[-1], hist["close"].iloc[-1])
        self.assertGreater(bands["upper"].iloc[-1], hist["close"].iloc[-1])

    def test_stochastic_high_near_range_high(self):
        hist = make_trending_hist(step=1.0)
        k, d = indicators.compute_stochastic(hist)
        self.assertGreater(k.iloc[-1], 80)

    def test_adx_plus_di_leads_in_uptrend(self):
        hist = make_trending_hist(step=1.0)
        adx = indicators.compute_adx(hist)
        self.assertGreater(adx["plus_di"].iloc[-1], adx["minus_di"].iloc[-1])

    def test_obv_rises_in_uptrend(self):
        hist = make_trending_hist(step=1.0)
        obv = indicators.compute_obv(hist)
        self.assertGreater(obv.iloc[-1], obv.iloc[0])

    def test_pivot_levels_ordering(self):
        hist = make_trending_hist()
        pivots = indicators.compute_pivot_levels(hist)
        self.assertLess(pivots["s2"], pivots["s1"])
        self.assertLess(pivots["s1"], pivots["pivot"])
        self.assertLess(pivots["pivot"], pivots["r1"])
        self.assertLess(pivots["r1"], pivots["r2"])

    def test_fibonacci_levels_between_swing(self):
        hist = make_trending_hist(n=70, step=1.0)
        fib = indicators.compute_fibonacci_retracement(hist)
        self.assertIsNotNone(fib)
        self.assertLess(fib["swing_low"], fib["fib_500"])
        self.assertLess(fib["fib_500"], fib["swing_high"])

    def test_detect_gap_flags_large_open_gap(self):
        hist = make_trending_hist(n=10, step=0.0, noise=0.0)
        hist.iloc[-1, hist.columns.get_loc("open")] = hist["close"].iloc[-2] * 1.05
        hist.iloc[-1, hist.columns.get_loc("high")] = hist["open"].iloc[-1] + 1
        hist.iloc[-1, hist.columns.get_loc("low")] = hist["open"].iloc[-1] - 0.5
        hist.iloc[-1, hist.columns.get_loc("close")] = hist["open"].iloc[-1] + 0.5
        gap = indicators.detect_gap(hist)
        self.assertTrue(gap["present"])
        self.assertEqual(gap["direction"], "up")


if __name__ == "__main__":
    unittest.main()
