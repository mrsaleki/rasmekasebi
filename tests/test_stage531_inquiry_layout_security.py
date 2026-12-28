# -*- coding: utf-8 -*-
"""Regression tests for the Stage531 online-inquiry layout and credential UX."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "src/rasme_kasebi_persian/ui/main_window.py").read_text(encoding="utf-8")
SCREEN_PATH = ROOT / "src/rasme_kasebi_persian/ui/cheque_inquiry_screen.py"
SCREEN = SCREEN_PATH.read_text(encoding="utf-8")
HELP = (ROOT / "support_service/local_fallback/knowledge_base/articles/006-05_guide.txt").read_text(encoding="utf-8")


class Stage531InquiryLayoutSourceTests(unittest.TestCase):
    def test_full_page_has_vertical_canvas_scrollbar_and_mousewheel_route(self):
        self.assertIn('self.canvas = tk.Canvas(', SCREEN)
        self.assertIn('self.page_scrollbar = ttk.Scrollbar(self.frame, orient="vertical", command=self.canvas.yview)', SCREEN)
        self.assertIn('self.canvas.configure(yscrollcommand=self.page_scrollbar.set)', SCREEN)
        self.assertIn('bind_mousewheel_scrolling(self.canvas, self.frame, axis="y")', SCREEN)
        self.assertIn('self.canvas.configure(scrollregion=self.canvas.bbox("all"))', SCREEN)

    def test_inquiry_fields_are_equal_width_and_rtl_aligned(self):
        self.assertIn('form.grid_columnconfigure(0, weight=1)', SCREEN)
        self.assertIn('form.grid_columnconfigure(1, weight=0)', SCREEN)
        self.assertIn('justify="right", width=42', SCREEN)
        self.assertIn('sticky="e", padx=(8, 10), pady=6', SCREEN)
        self.assertIn('sticky="e", padx=8, pady=5', SCREEN)

    def test_jalali_calendar_is_attached_to_birth_date(self):
        self.assertIn('from rasme_kasebi_persian.ui.date_field import build_jalali_date_input', SCREEN)
        self.assertIn('holder = build_jalali_date_input(', SCREEN)
        self.assertIn('width=42, bg=self.colors["surface"]', SCREEN)
        self.assertIn('("تاریخ تولد شمسی", self.birth_date, "birth_date")', SCREEN)

    def test_connection_token_entry_is_right_aligned(self):
        self.assertIn('justify="right", width=48, exportselection=False', SCREEN)

    def test_rtl_connection_row_places_secret_field_before_left_paste_button(self):
        entry_pack = SCREEN.index('self.token_entry.pack(side="right", fill="x", expand=True, ipady=4)')
        button_pack = SCREEN.index('self.paste_token_button.pack(side="right", padx=(6, 0))')
        self.assertLess(entry_pack, button_pack)

    def test_birth_date_entry_uses_same_vertical_padding_as_other_fields(self):
        self.assertIn('holder.entry.pack_configure(ipady=3)', SCREEN)

    def test_credentials_can_be_staged_while_live_inquiry_operations_stay_disabled(self):
        flags = (ROOT / "src/rasme_kasebi_persian/feature_flags.py").read_text(encoding="utf-8")
        self.assertIn("INQUIRY_CREDENTIALS_CONFIG_ENABLED = True", flags)
        self.assertIn("INQUIRY_OPERATIONS_ENABLED = False", flags)
        self.assertIn("if not self.credentials_edit_enabled:", SCREEN)
        self.assertIn("if not INQUIRY_OPERATIONS_ENABLED:", SCREEN)

    def test_numeric_fields_are_localized_and_normalized_before_api(self):
        self.assertIn('localized = to_persian_digits(current)', SCREEN)
        self.assertIn('sayad = to_standard_digits(self.sayad_id.get()).strip()', SCREEN)
        self.assertIn('person = to_standard_digits(self.person_id.get()).strip()', SCREEN)
        self.assertIn('mobile = to_standard_digits(self.mobile.get()).strip()', SCREEN)
        self.assertIn('birth = to_standard_digits(self.birth_date.get()).strip()', SCREEN)
        self.assertIn('card = to_standard_digits(self.card_number.get()).strip()', SCREEN)

    def test_token_can_only_be_pasted_and_is_removed_from_entry_and_clipboard(self):
        self.assertIn('self.token_entry.bind("<<Paste>>", self._capture_token_from_clipboard, add="+")', SCREEN)
        self.assertIn('"<Control-v>", "<Control-V>", "<Shift-Insert>"', SCREEN)
        self.assertIn('"<<Copy>>", "<<Cut>>", "<Control-c>", "<Control-C>"', SCREEN)
        self.assertIn('exportselection=False', SCREEN)
        self.assertIn('self._pending_token = token', SCREEN)
        self.assertIn('self.api_token.set("")', SCREEN)
        self.assertIn('self.root.clipboard_clear()', SCREEN)
        self.assertIn('self._pending_token or self.api_token.get()', SCREEN)
        self.assertIn('self._pending_token = ""', SCREEN)

    def test_provider_labels_describe_service_not_brand_name(self):
        self.assertIn('("تطبیق کد ملی و شماره موبایل", "shahkar")', SCREEN)
        self.assertIn('("تطبیق مالکیت کارت بانکی با کد ملی", "card_match")', SCREEN)
        self.assertNotIn('("شاهکار", "shahkar")', SCREEN)
        self.assertIn("service.shahkar(person, mobile)", SCREEN)  # Internal API adapter is unchanged.

    def test_help_article_matches_the_new_navigation_path(self):
        self.assertIn('اطلاعات پایه ← صندوق‌ها و حساب‌های بانکی ← اشخاص و طرف‌حساب‌ها ← استعلامات آنلاین', HELP)
        self.assertNotIn('مسیر ورود: منوی اصلی ← استعلامات آنلاین', HELP)


class _FakeVariable:
    def __init__(self, value=""):
        self.value = value
        self.callbacks = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in list(self.callbacks):
            callback()

    def trace_add(self, _mode, callback):
        self.callbacks.append(callback)


class _FakeEntry:
    def __init__(self):
        self.cursor = 0
        self.bindings = {}

    def index(self, _name):
        return self.cursor

    def icursor(self, value):
        self.cursor = value

    def bind(self, sequence, callback, add=None):
        self.bindings[sequence] = callback


class _FakeRoot:
    def __init__(self, clipboard):
        self.clipboard = clipboard
        self.cleared = False

    def clipboard_get(self):
        if self.cleared or not self.clipboard:
            raise RuntimeError("empty clipboard")
        return self.clipboard

    def clipboard_clear(self):
        self.clipboard = ""
        self.cleared = True


class _FakeLabel:
    def __init__(self):
        self.text = ""

    def configure(self, **kwargs):
        self.text = kwargs.get("text", self.text)


class Stage531InquiryBehaviorTests(unittest.TestCase):
    def test_paste_keeps_secret_in_memory_only_and_clears_visible_field_and_clipboard(self):
        from rasme_kasebi_persian.ui.cheque_inquiry_screen import ChequeInquiryFrame

        page = ChequeInquiryFrame.__new__(ChequeInquiryFrame)
        page.preview_only = True  # Live API remains disabled in development preview.
        page.credentials_edit_enabled = True  # Secure token staging is a separate capability.
        page.root = _FakeRoot("TEST_SECRET_531")
        page._pending_token = ""
        page.api_token = _FakeVariable("")
        page.token_status_label = _FakeLabel()
        result = page._capture_token_from_clipboard()

        self.assertEqual(result, "break")
        self.assertEqual(page._pending_token, "TEST_SECRET_531")
        self.assertEqual(page.api_token.get(), "")
        self.assertEqual(page.root.clipboard, "")
        self.assertNotIn("TEST_SECRET_531", page.token_status_label.text)

    def test_copy_and_cut_shortcuts_are_blocked(self):
        from rasme_kasebi_persian.ui.cheque_inquiry_screen import ChequeInquiryFrame
        self.assertEqual(ChequeInquiryFrame._block_token_copy(), "break")

    def test_development_preview_can_store_credential_without_live_api(self):
        from unittest.mock import patch
        from rasme_kasebi_persian.ui.cheque_inquiry_screen import ChequeInquiryFrame

        page = ChequeInquiryFrame.__new__(ChequeInquiryFrame)
        page.preview_only = True
        page.credentials_edit_enabled = True
        page.data_directory = "isolated-dev-profile"
        page._pending_token = "TEST_SECRET_SAVE_532"
        page.api_token = _FakeVariable("")
        page.root = _FakeRoot("")
        page.token_status_label = _FakeLabel()
        with patch("rasme_kasebi_persian.ui.cheque_inquiry_screen.save_local_token") as save, \
             patch("rasme_kasebi_persian.ui.cheque_inquiry_screen.messagebox.showinfo"):
            self.assertTrue(page.save_token())
        save.assert_called_once_with("isolated-dev-profile", "TEST_SECRET_SAVE_532")
        self.assertEqual(page._pending_token, "")
        self.assertNotIn("TEST_SECRET_SAVE_532", page.token_status_label.text)

    def test_numeric_entry_trace_converts_latin_and_arabic_digits_to_persian(self):
        from rasme_kasebi_persian.ui.cheque_inquiry_screen import ChequeInquiryFrame

        page = ChequeInquiryFrame.__new__(ChequeInquiryFrame)
        page._digit_trace_guards = set()
        variable = _FakeVariable("123")
        entry = _FakeEntry()
        entry.cursor = 3
        page._bind_persian_digits(variable, entry)
        self.assertEqual(variable.get(), "۱۲۳")
        self.assertEqual(entry.cursor, 3)
        variable.set("٤٥٦")
        self.assertEqual(variable.get(), "۴۵۶")


if __name__ == "__main__":
    unittest.main()
