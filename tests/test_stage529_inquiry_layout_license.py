# -*- coding: utf-8 -*-
"""Stage531 regression checks for the inquiry add-on's layout and licensing."""
from pathlib import Path
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MAIN_PATH = ROOT / "src/rasme_kasebi_persian/ui/main_window.py"
SCREEN_PATH = ROOT / "src/rasme_kasebi_persian/ui/cheque_inquiry_screen.py"


class Stage529InquiryLayoutAndLicenseTests(unittest.TestCase):
    def test_inquiry_is_after_cashboxes_and_parties_inside_information_base(self):
        import ast
        source = MAIN_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source)
        menus_node = next(
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "MENUS" for target in node.targets)
        )
        info_node = next(
            element for element in menus_node.value.elts
            if isinstance(element, ast.Tuple)
            and isinstance(element.elts[0], ast.Constant)
            and element.elts[0].value == "اطلاعات پایه"
        )
        info = ast.literal_eval(info_node.elts[1])
        indexes = [
            info.index("صندوق‌ها و حساب‌های بانکی"),
            info.index("اشخاص و طرف‌حساب‌ها"),
            info.index("استعلامات آنلاین"),
        ]
        self.assertEqual(indexes, sorted(indexes))
        self.assertEqual(indexes, [1, 2, 3])
        self.assertFalse(any(
            isinstance(element, ast.Tuple) and isinstance(element.elts[0], ast.Constant)
            and element.elts[0].value == "استعلامات آنلاین"
            for element in menus_node.value.elts
        ))
        finance_node = next(
            element for element in menus_node.value.elts
            if isinstance(element, ast.Tuple) and isinstance(element.elts[0], ast.Constant)
            and element.elts[0].value == "امور مالی"
        )
        self.assertNotIn("استعلامات آنلاین", ast.literal_eval(finance_node.elts[1]))

    def test_commercial_module_requires_its_own_signed_entitlement(self):
        import sys
        source = str(ROOT / "src")
        if source not in sys.path:
            sys.path.insert(0, source)
        import rasme_kasebi_persian.ui.main_window as main_module
        from rasme_kasebi_persian.ui.main_window import RasmeKasebiWindow

        class Policy:
            def __init__(self, allowed):
                self.allowed = allowed
            def allows_page(self, page, action="view"):
                return page == "استعلامات آنلاین" and action == "view" and self.allowed

        window = RasmeKasebiWindow.__new__(RasmeKasebiWindow)
        window.permissions = {"parties.view"}
        window.financial_setup_service = None
        window.module_access_policy = Policy(False)
        with mock.patch.object(main_module, "INQUIRY_MENU_ENABLED", False):
            self.assertFalse(window._can_open_page("استعلامات آنلاین"))
            window.module_access_policy = Policy(True)
            self.assertTrue(window._can_open_page("استعلامات آنلاین"))
            window.permissions = {"cashbank.view"}
            self.assertFalse(window._can_open_page("استعلامات آنلاین"))
            window.permissions = {"parties.view"}
            window.module_access_policy = None
            self.assertFalse(window._can_open_page("استعلامات آنلاین"))

    def test_module_catalog_is_independent_of_finance(self):
        licensing = (ROOT / "src/rasme_shared_core/licensing.py").read_text(encoding="utf-8")
        block = licensing.split('"cheque_inquiry": {', 1)[1].split('},', 1)[0]
        self.assertIn('"dependencies": ("core",)', block)
        self.assertNotIn('"finance"', block)
        self.assertIn('"استعلامات آنلاین": "cheque_inquiry"', licensing)

    def test_page_has_full_vertical_scroll_and_a_shared_mousewheel_handler(self):
        screen = SCREEN_PATH.read_text(encoding="utf-8")
        self.assertIn('self.canvas = tk.Canvas(', screen)
        self.assertIn('self.page_scrollbar = ttk.Scrollbar(self.frame, orient="vertical", command=self.canvas.yview)', screen)
        self.assertIn('self.canvas.configure(yscrollcommand=self.page_scrollbar.set)', screen)
        self.assertIn('self.page_content.bind("<Configure>", self._sync_page_scrollregion, add="+")', screen)
        self.assertIn('bind_mousewheel_scrolling(self.canvas, self.frame, axis="y")', screen)

    def test_labels_and_all_input_entries_use_right_alignment_and_equal_width(self):
        screen = SCREEN_PATH.read_text(encoding="utf-8")
        self.assertIn('form.grid_columnconfigure(0, weight=1)', screen)
        self.assertIn('form.grid_columnconfigure(1, weight=0)', screen)
        self.assertIn('justify="right", width=42', screen)
        self.assertIn('holder.grid(row=row, column=0, sticky="e"', screen)
        self.assertIn('justify="right", width=42', screen)
        self.assertIn('holder = build_jalali_date_input(', screen)

    def test_connection_token_field_is_right_aligned_and_not_exportable(self):
        screen = SCREEN_PATH.read_text(encoding="utf-8")
        self.assertIn('justify="right", width=48, exportselection=False', screen)

    def test_paste_only_token_handling_masks_and_clears_the_secret(self):
        screen = SCREEN_PATH.read_text(encoding="utf-8")
        self.assertIn('show="*"', screen)
        self.assertIn('exportselection=False', screen)
        self.assertIn('self.token_entry.bind("<<Paste>>", self._capture_token_from_clipboard, add="+")', screen)
        self.assertIn('"<<Copy>>", "<<Cut>>", "<Control-c>", "<Control-C>"', screen)
        self.assertIn('self._pending_token = token', screen)
        self.assertIn('self.api_token.set("")', screen)
        self.assertIn('self.root.clipboard_clear()', screen)
        self.assertIn('self._pending_token or self.api_token.get()', screen)

    def test_birth_date_uses_shared_jalali_calendar_and_persian_digits(self):
        screen = SCREEN_PATH.read_text(encoding="utf-8")
        self.assertIn('from rasme_kasebi_persian.ui.date_field import build_jalali_date_input', screen)
        self.assertIn('width=42, bg=self.colors["surface"]', screen)
        self.assertIn('localized = to_persian_digits(current)', screen)
        self.assertIn('birth = to_standard_digits(self.birth_date.get()).strip()', screen)


if __name__ == "__main__":
    unittest.main()
