import unittest

from app.strategy import suggest_strategies


def base_snap(**overrides):
    snap = {
        "close": 100.0,
        "sma200": 100.0,
        "rsi14": 55.0,
        "atr_pct": 1.0,
        "relative_volume": 1.0,
        "pullback_to_ema20_pct": 0.0,
        "price_action": {
            "always_in": "neutral",
            "trend_state": "trading range",
            "bull_score": 0,
            "bear_score": 0,
            "breakout_pullback": None,
            "wedge_warning": None,
            "notes": [],
        },
    }
    snap.update(overrides)
    return snap


class StrategyTests(unittest.TestCase):
    def test_empty_snapshot_returns_no_strategies(self):
        self.assertEqual(suggest_strategies({}, {}), [])

    def test_scalp_fits_on_high_volume_and_range(self):
        snap = base_snap(relative_volume=2.0, atr_pct=3.0)
        strategies = suggest_strategies(snap, {})
        scalp = next(s for s in strategies if s["key"] == "scalp")
        self.assertTrue(scalp["applies"])

    def test_swing_call_fits_when_always_in_long_and_rsi_constructive(self):
        snap = base_snap(rsi14=58.0, price_action={**base_snap()["price_action"], "always_in": "long", "bull_score": 2, "bear_score": 0})
        strategies = suggest_strategies(snap, {})
        swing_call = next(s for s in strategies if s["key"] == "swing_call")
        self.assertTrue(swing_call["applies"])

    def test_long_shares_fits_on_pullback_to_trend(self):
        snap = base_snap(close=105.0, sma200=90.0, pullback_to_ema20_pct=1.0)
        strategies = suggest_strategies(snap, {})
        long_shares = next(s for s in strategies if s["key"] == "long_shares")
        self.assertTrue(long_shares["applies"])

    def test_leap_call_fits_well_below_52w_high_and_stabilizing(self):
        snap = base_snap(close=80.0, price_action={**base_snap()["price_action"], "bull_score": 1, "bear_score": 0, "trend_state": "trading range"})
        fundamentals = {"fifty_two_week_high": 120.0, "fifty_two_week_low": 60.0}
        strategies = suggest_strategies(snap, fundamentals)
        leap = next(s for s in strategies if s["key"] == "leap_call")
        self.assertTrue(leap["applies"])

    def test_cash_secured_put_fits_near_52w_low_and_oversold(self):
        snap = base_snap(close=62.0, rsi14=35.0, price_action={**base_snap()["price_action"], "bull_score": 1, "bear_score": 1})
        fundamentals = {"fifty_two_week_high": 120.0, "fifty_two_week_low": 60.0}
        strategies = suggest_strategies(snap, fundamentals)
        put = next(s for s in strategies if s["key"] == "cash_secured_put")
        self.assertTrue(put["applies"])

    def test_neutral_snapshot_fits_nothing(self):
        snap = base_snap()
        strategies = suggest_strategies(snap, {})
        self.assertFalse(any(s["applies"] for s in strategies))

    def test_every_strategy_has_rationale_even_when_not_a_fit(self):
        snap = base_snap()
        strategies = suggest_strategies(snap, {})
        for s in strategies:
            self.assertTrue(s["rationale"])


if __name__ == "__main__":
    unittest.main()
