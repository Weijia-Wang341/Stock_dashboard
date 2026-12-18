import unittest

from app.scoring import make_scan_row, score_swing_candidate, summarize_news


class ScoringTests(unittest.TestCase):
    def test_news_presence_does_not_raise_the_bullish_score(self):
        snap = {"close": 50.0, "sma20": 55.0, "price_action": {}}
        without_news = score_swing_candidate(snap, {}, [])
        with_news = score_swing_candidate(snap, {}, [{"title": "Company cuts guidance after earnings miss"}])
        self.assertEqual(without_news[0], with_news[0])
        self.assertEqual(without_news[2], with_news[2])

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
            "stoch_k": 60.0,
            "stoch_d": 55.0,
            "adx": 25.0,
            "plus_di": 30.0,
            "minus_di": 15.0,
            "obv_trend": "rising",
            "relative_strength_trend_pct": 1.2,
            "bb_pct_b": 0.9,
            "bb_bandwidth": 0.05,
            "price_action": {
                "bull_score": 3,
                "bear_score": 0,
                "notes": ["strong bull close near the high", "2 consecutive bull bars"],
                "always_in": "long",
                "breakout_pullback": None,
                "spike_and_channel": None,
                "wedge_warning": None,
                "double_pattern": None,
            },
        }

        score, reasons, setup = score_swing_candidate(snap, {}, [])

        self.assertGreaterEqual(score, 10)
        self.assertEqual(setup, "A-watch")
        self.assertIn("strong bull close near the high", reasons)

    def test_score_swing_candidate_weak_setup_is_avoid(self):
        snap = {"close": 50.0, "sma20": 55.0, "sma50": 60.0, "sma200": 65.0, "price_action": {}}
        score, reasons, setup = score_swing_candidate(snap, {}, [])
        self.assertEqual(setup, "Avoid/Wait")

    def test_summarize_news_extracts_topics(self):
        news = [{"title": "Company announces AI cloud partnership deal", "description": "", "publisher": "Reuters", "insights": []}]
        summary = summarize_news(news)
        self.assertIn("AI", summary)
        self.assertIn("cloud", summary)

    def test_summarize_news_empty(self):
        self.assertEqual(summarize_news([]), "No trusted 24h news")

    def test_make_scan_row_includes_tags_and_strategy_fits(self):
        snap = {
            "ticker": "TEST",
            "close": 100.0,
            "price_action": {"notes": [], "always_in": "neutral"},
        }
        row = make_scan_row("TEST", snap, {}, [], score=5, reasons=["reason"], setup="Developing")
        self.assertIn("tags", row)
        self.assertIn("strategy_fits", row)
        self.assertEqual(row["symbol"], "TEST")


if __name__ == "__main__":
    unittest.main()
