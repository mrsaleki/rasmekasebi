from pathlib import Path
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
POLICY = PROJECT_ROOT / "src/rasme_kasebi_persian/ui/global_messagebox_policy.py"


class MessageBoxDeadlockPreventionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = POLICY.read_text(encoding="utf-8")

    def test_worker_thread_is_detected_before_any_tk_window_is_created(self):
        guard = self.source.index("threading.get_ident() != _UI_THREAD_ID")
        create = self.source.index("dialog = tk.Toplevel(owner)")
        self.assertLess(guard, create)
        self.assertIn("_PENDING_DIALOGS.put((self, queued_options))", self.source)
        self.assertIn("return safe_result", self.source)

    def test_dialog_is_mapped_before_grab_is_taken(self):
        visible = self.source.index("dialog.wait_visibility()")
        grab = self.source.index("dialog.grab_set()", visible)
        self.assertLess(visible, grab)

    def test_hidden_startup_root_is_not_set_as_transient_parent(self):
        self.assertIn("if owner.winfo_viewable():\n                dialog.transient(owner)", self.source)

    def test_previous_modal_grab_is_restored_after_dialog_closes(self):
        self.assertIn("previous_grab = owner.grab_current()", self.source)
        self.assertIn("if previous_grab.winfo_exists():\n                    previous_grab.grab_set()", self.source)

    def test_worker_confirmation_returns_safe_answer_and_shows_notice(self):
        self.assertIn('"type": "ok", "icon": "warning", "title": "تأیید لازم است"', self.source)
        self.assertIn("برای جلوگیری از ادامهٔ ناخواسته", self.source)
        self.assertIn("safe_choice", self.source)

    def test_ui_queue_poller_is_installed_once_root_is_available(self):
        self.assertIn("_start_message_queue_poller(root)", self.source)
        self.assertIn("root.after(60, poll)", self.source)


if __name__ == "__main__":
    unittest.main()
