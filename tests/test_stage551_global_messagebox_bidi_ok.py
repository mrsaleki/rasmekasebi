import re
import unittest
from pathlib import Path

from rasme_kasebi_persian.ui.global_messagebox_policy import (
    format_rtl_dialog_text, _BUTTONS, _SAFE_DEFAULT, create_inline_rtl_message_view,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE = "پیش‌نویس فاکتور FFR-14051005-001-0001 ذخیره شد؛ هنوز اثری بر موجودی ندارد."
BIDI_CONTROLS = re.compile(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


class GlobalMessageBoxPolicyTests(unittest.TestCase):
    def test_logical_message_and_document_id_are_not_modified(self):
        self.assertEqual(format_rtl_dialog_text(SAMPLE), SAMPLE)
        self.assertNotIn("\n", format_rtl_dialog_text(SAMPLE))
        self.assertFalse(BIDI_CONTROLS.search(format_rtl_dialog_text(SAMPLE)))

    def test_multiple_ids_remain_inline_in_original_order(self):
        source = "سند اول FFR-1001 و سپس BAR-2002 ثبت شد"
        rendered = format_rtl_dialog_text(source)
        self.assertEqual(rendered, source)
        self.assertLess(rendered.index("FFR-1001"), rendered.index("BAR-2002"))

    def test_titles_are_not_rewritten(self):
        title = "پیام برای سند FFR-14051005-0011-0001"
        self.assertEqual(format_rtl_dialog_text(title, separate_identifiers=False), title)

    def test_ltr_only_diagnostic_is_unchanged(self):
        source = "RuntimeError: SQLITE_BUSY in table parties"
        self.assertEqual(format_rtl_dialog_text(source), source)

    def test_no_whole_message_reshaping_or_visual_reordering(self):
        source = (PROJECT_ROOT / "src/rasme_kasebi_persian/ui/global_messagebox_policy.py").read_text(encoding="utf-8")
        self.assertNotIn("arabic_reshaper", source)
        self.assertNotIn("from bidi.algorithm import get_display", source)

    def test_all_standard_tk_messagebox_types_have_persian_buttons(self):
        expected = {
            "ok": {"تأیید"}, "okcancel": {"تأیید", "انصراف"},
            "yesno": {"بله", "خیر"}, "yesnocancel": {"بله", "خیر", "انصراف"},
            "retrycancel": {"تلاش دوباره", "انصراف"},
            "abortretryignore": {"توقف عملیات", "تلاش دوباره", "نادیده گرفتن"},
        }
        actual = {kind: {label for _choice, label in buttons} for kind, buttons in _BUTTONS.items()}
        self.assertEqual(actual, expected)
        self.assertNotIn("OK", {label for labels in actual.values() for label in labels})

    def test_confirmation_dialogs_use_safe_defaults(self):
        self.assertEqual(_SAFE_DEFAULT["okcancel"], "cancel")
        self.assertEqual(_SAFE_DEFAULT["yesno"], "no")
        self.assertEqual(_SAFE_DEFAULT["yesnocancel"], "cancel")

    def test_global_policy_is_installed_before_application_controller_import(self):
        source = (PROJECT_ROOT / "run_rasme.py").read_text(encoding="utf-8")
        self.assertLess(source.index("install_global_messagebox_policy"), source.index("from rasme_kasebi_persian.application.app_controller import ApplicationController"))

    def test_custom_yes_no_dialog_uses_shared_inline_renderer_and_persian_buttons(self):
        source = (PROJECT_ROOT / "src/rasme_kasebi_persian/ui/localized_dialogs.py").read_text(encoding="utf-8")
        self.assertIn("create_inline_rtl_message_view", source)
        self.assertIn('text="بله"', source)
        self.assertIn('text="خیر"', source)

    def test_simpledialog_buttons_are_persian(self):
        source = (PROJECT_ROOT / "src/rasme_kasebi_persian/ui/global_messagebox_policy.py").read_text(encoding="utf-8")
        self.assertIn('text="تأیید"', source)
        self.assertIn('text="انصراف"', source)

    def test_qt_global_event_filter_translates_standard_ok_buttons(self):
        source = (PROJECT_ROOT / "src/rasme_kasebi_persian/qt_ui/language_style.py").read_text(encoding="utf-8")
        self.assertIn('("Ok", "تأیید")', source)
        self.assertIn("application.installEventFilter(_QT_MESSAGEBOX_EVENT_FILTER)", source)


if __name__ == "__main__":
    unittest.main()
