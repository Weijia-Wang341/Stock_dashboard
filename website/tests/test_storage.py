import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import config, storage


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = TemporaryDirectory()
        tmp_path = Path(self.tmpdir.name)
        self.patches = [
            patch.object(config, "WATCHLIST_CSV", tmp_path / "watchlist.csv"),
            patch.object(config, "HOLDINGS_CSV", tmp_path / "holdings.csv"),
            patch.object(config, "NOTES_DIR", tmp_path / "notes"),
            patch.object(config, "PLAYBOOK_JSONL", tmp_path / "notes" / "playbook.jsonl"),
            patch.object(config, "SCAN_HISTORY_DIR", tmp_path / "scan_history"),
        ]
        for p in self.patches:
            p.start()
        (tmp_path / "notes").mkdir(parents=True, exist_ok=True)
        (tmp_path / "scan_history").mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmpdir.cleanup()

    def test_watchlist_defaults_when_no_csv(self):
        items = storage.load_watchlist()
        self.assertTrue(len(items) > 0)
        self.assertEqual(items[0]["symbol"], config.DEFAULT_WATCHLIST[0])

    def test_add_and_remove_watchlist_symbol(self):
        storage.add_watchlist_symbol("aapl", notes="test", tags="Software, Cloud")
        symbols = storage.watchlist_symbols()
        self.assertIn("AAPL", symbols)

        items = storage.load_watchlist()
        added = next(item for item in items if item["symbol"] == "AAPL")
        self.assertEqual(added["tags"], ["Software", "Cloud"])

        storage.remove_watchlist_symbol("aapl")
        self.assertNotIn("AAPL", storage.watchlist_symbols())

    def test_update_watchlist_tags_round_trips(self):
        storage.add_watchlist_symbol("MSFT")
        storage.update_watchlist_tags("MSFT", "Cloud, AI")
        tags = storage.get_tags_for_symbol("MSFT")
        self.assertEqual(tags, ["Cloud", "AI"])

    def test_add_duplicate_symbol_is_noop(self):
        storage.add_watchlist_symbol("NVDA")
        before = len(storage.load_watchlist())
        storage.add_watchlist_symbol("nvda")
        after = len(storage.load_watchlist())
        self.assertEqual(before, after)

    def test_holdings_round_trip(self):
        storage.add_holding_symbol("IBM", tags="Enterprise")
        self.assertIn("IBM", storage.holdings_symbols())
        storage.remove_holding_symbol("IBM")
        self.assertNotIn("IBM", storage.holdings_symbols())

    def test_notes_persist(self):
        storage.save_notes("ORCL", thesis="long-term bull", earnings_notes="beat and raised")
        notes = storage.get_notes("ORCL")
        self.assertEqual(notes["thesis"], "long-term bull")
        self.assertTrue(notes["updated_at"])

    def test_notes_default_when_missing(self):
        notes = storage.get_notes("NOPE")
        self.assertEqual(notes["thesis"], "")

    def test_playbook_entries_round_trip(self):
        storage.append_playbook_entry("Watched for a false breakout today", symbol="SPY")
        entries = storage.load_playbook_entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["symbol"], "SPY")

    def test_scan_history_save_list_load(self):
        rows = [{"symbol": "AAPL", "score": 5, "setup": "Developing", "reasons": []}]
        path = storage.save_scan_history(rows, label="test")
        snapshots = storage.list_scan_history()
        self.assertIn(path, snapshots)
        payload = storage.load_scan_history(path)
        self.assertEqual(payload["items"][0]["symbol"], "AAPL")

    def test_diff_scan_history_detects_added_and_dropped(self):
        older = {"items": [{"symbol": "AAPL", "score": 5}, {"symbol": "MSFT", "score": 4}]}
        newer = {"items": [{"symbol": "AAPL", "score": 8}, {"symbol": "NVDA", "score": 6}]}
        diff = storage.diff_scan_history(older, newer)
        self.assertEqual(diff["added"], ["NVDA"])
        self.assertEqual(diff["dropped"], ["MSFT"])
        self.assertEqual(diff["score_changes"], [{"symbol": "AAPL", "old_score": 5, "new_score": 8}])

    def test_all_known_tags_includes_suggested_and_custom(self):
        storage.add_watchlist_symbol("COST", tags="Retail, Grocery")
        tags = storage.all_known_tags()
        self.assertIn("Grocery", tags)
        self.assertIn("Software", tags)


if __name__ == "__main__":
    unittest.main()
