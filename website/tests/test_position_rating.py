import unittest

from app.position_rating import rate_position


def base_snap(**overrides):
    """A deliberately flat/neutral read: close sits exactly on both moving averages (so
    neither the bullish nor bearish trend branch fires), RSI is dead-center, and MACD
    histogram is exactly zero (not positive, so it lands in the mildly-bearish branch —
    offsetting the +1 from RSI back to a net-zero score)."""
    snap = {
        "close": 100.0,
        "sma50": 100.0,
        "sma200": 100.0,
        "rsi14": 50.0,
        "macd_hist": 0.0,
        "distance_to_20d_high": 10.0,
        "pullback_to_ema20_pct": 0.0,
        "relative_strength_trend_pct": 0.0,
        "price_action": {
            "always_in": "neutral",
            "trend_state": "trading range",
            "bull_score": 0,
            "bear_score": 0,
            "breakout_pullback": None,
            "notes": [],
        },
    }
    snap.update(overrides)
    return snap


class PositionRatingTests(unittest.TestCase):
    def test_empty_snapshot_defaults_to_hold(self):
        result = rate_position({})
        self.assertEqual(result["rating"], "Hold")

    def test_strong_uptrend_rates_strong_buy(self):
        snap = base_snap(
            close=120.0,
            sma50=110.0,
            sma200=100.0,
            rsi14=60.0,
            macd_hist=1.0,
            distance_to_20d_high=1.0,
            price_action={
                "always_in": "long",
                "trend_state": "trend up",
                "bull_score": 3,
                "bear_score": 0,
                "breakout_pullback": "first pullback to the 20D EMA after a recent breakout",
                "notes": [],
            },
        )
        result = rate_position(snap)
        self.assertEqual(result["rating"], "Strong Buy")
        self.assertGreater(result["score"], 6)

    def test_broken_trend_with_bear_price_action_rates_sell_or_worse(self):
        snap = base_snap(
            close=80.0,
            sma50=95.0,
            sma200=100.0,
            rsi14=35.0,
            macd_hist=-0.5,
            distance_to_20d_high=20.0,
            relative_strength_trend_pct=-2.0,
            price_action={
                "always_in": "short",
                "trend_state": "trend down",
                "bull_score": 0,
                "bear_score": 3,
                "breakout_pullback": None,
                "notes": ["strong bear close near the low"],
            },
        )
        result = rate_position(snap)
        self.assertIn(result["rating"], ("Sell / Trim", "Strong Sell", "Short (advanced, high risk)"))

    def test_severe_breakdown_with_short_conditions_flags_short_candidate(self):
        snap = base_snap(
            close=70.0,
            sma50=90.0,
            sma200=100.0,
            rsi14=25.0,
            macd_hist=-1.0,
            distance_to_20d_high=30.0,
            relative_strength_trend_pct=-3.0,
            price_action={
                "always_in": "short",
                "trend_state": "trend down",
                "bull_score": 0,
                "bear_score": 4,
                "breakout_pullback": None,
                "notes": ["strong bear close near the low", "lower high and lower low"],
            },
        )
        result = rate_position(snap)
        self.assertTrue(result["short_candidate"])
        self.assertEqual(result["rating"], "Short (advanced, high risk)")

    def test_neutral_snapshot_rates_hold(self):
        result = rate_position(base_snap())
        self.assertEqual(result["rating"], "Hold")

    def test_earnings_date_adds_caution_reason(self):
        snap = base_snap()
        result = rate_position(snap, fundamentals={"earnings_date": "2026-02-01"})
        self.assertTrue(any("Earnings coming up on 2026-02-01" in r for r in result["reasons"]))

    def test_every_rating_has_disclaimer(self):
        result = rate_position(base_snap())
        self.assertTrue(result["disclaimer"])

    def test_summary_is_a_plain_sentence_starting_with_the_rating(self):
        snap = base_snap(
            close=80.0,
            sma50=95.0,
            sma200=100.0,
            macd_hist=-0.5,
            relative_strength_trend_pct=-2.0,
            price_action={
                "always_in": "neutral",
                "trend_state": "trading range",
                "bull_score": 0,
                "bear_score": 1,
                "breakout_pullback": None,
                "notes": ["strong bear close near the low"],
            },
        )
        result = rate_position(snap)
        self.assertTrue(result["summary"].startswith(result["rating"]))
        self.assertTrue(result["summary"].endswith("."))
        # Should read as prose, not a bare bullet fragment.
        self.assertIn(" — ", result["summary"])


if __name__ == "__main__":
    unittest.main()
