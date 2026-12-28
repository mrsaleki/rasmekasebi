# -*- coding: utf-8 -*-
"""Ensure person-statement popups are disposed when the main page changes."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rasme_kasebi_persian.ui.party_ledger_screen import PartyLedgerFrame


class FakeRoot:
    def __init__(self):
        self.cancelled = []

    def after_cancel(self, job):
        self.cancelled.append(job)


class FakeWindow:
    def __init__(self):
        self.destroy_calls = 0
        self.bindings = []
        self.exists = True

    def bind(self, sequence, callback, add=None):
        self.bindings.append((sequence, callback, add))

    def winfo_exists(self):
        return self.exists

    def destroy(self):
        self.destroy_calls += 1
        self.exists = False


class PartyLedgerWindowLifecycleTests(unittest.TestCase):
    def _frame_without_tk(self):
        frame = object.__new__(PartyLedgerFrame)
        frame.root = FakeRoot()
        frame._owned_toplevels = set()
        frame._disposed = False
        frame._statement_load_generation = 3
        frame._statement_render_generation = 7
        frame._pending_statement_print = {"generation": 3, "party_id": "party-1"}
        frame._party_search_after_id = "after-search"
        frame._statement_poll_job = "after-poll"
        frame._statement_render_job = "after-render"
        return frame

    def test_dispose_closes_all_page_owned_windows_and_cancels_pending_callbacks(self):
        frame = self._frame_without_tk()
        windows = [FakeWindow(), FakeWindow(), FakeWindow()]
        frame._owned_toplevels.update(windows)

        frame.dispose()

        self.assertTrue(all(window.destroy_calls == 1 for window in windows))
        self.assertCountEqual(frame.root.cancelled, ["after-search", "after-poll", "after-render"])
        self.assertEqual(frame._statement_load_generation, 4)
        self.assertEqual(frame._statement_render_generation, 8)
        self.assertIsNone(frame._pending_statement_print)
        self.assertEqual(frame._owned_toplevels, set())

    def test_dispose_is_idempotent(self):
        frame = self._frame_without_tk()
        window = FakeWindow()
        frame._owned_toplevels.add(window)
        frame.dispose()
        frame.dispose()
        self.assertEqual(window.destroy_calls, 1)

    def test_registered_window_is_tracked_and_removes_itself_on_destroy(self):
        frame = self._frame_without_tk()
        window = FakeWindow()
        self.assertIs(frame._track_owned_toplevel(window), window)
        self.assertIn(window, frame._owned_toplevels)
        self.assertEqual(window.bindings[0][0], "<Destroy>")
        handler = window.bindings[0][1]
        class Event:
            widget = window
        handler(Event())
        self.assertNotIn(window, frame._owned_toplevels)

    def test_detail_windows_are_created_under_the_page_owner(self):
        source = (ROOT / "src/rasme_kasebi_persian/ui/party_ledger_screen.py").read_text(encoding="utf-8")
        self.assertIn('self._track_owned_toplevel(tk.Toplevel(self.frame))', source)
        self.assertIn('def dispose(self):', source)
        main_source = (ROOT / "src/rasme_kasebi_persian/ui/main_window.py").read_text(encoding="utf-8")
        self.assertIn('cleanup = getattr(view, "dispose", None)', main_source)


if __name__ == "__main__":
    unittest.main()
