# -*- coding: utf-8 -*-
"""Updated navigation contract for the licensed inquiry add-on in Stage529."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN_PATH = ROOT / "src/rasme_kasebi_persian/ui/main_window.py"
MAIN = MAIN_PATH.read_text(encoding="utf-8")
SCREEN = (ROOT / "src/rasme_kasebi_persian/ui/cheque_inquiry_screen.py").read_text(encoding="utf-8")
LICENSING = (ROOT / "src/rasme_shared_core/licensing.py").read_text(encoding="utf-8")
FLAGS = (ROOT / "src/rasme_kasebi_persian/feature_flags.py").read_text(encoding="utf-8")


class Stage529InquiryNavigationTests(unittest.TestCase):
    def test_inquiry_is_last_information_base_submenu_after_parties(self):
        import ast
        tree = ast.parse(MAIN)
        menus_node = next(node for node in tree.body if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == "MENUS" for target in node.targets))
        info_node = next(
            element for element in menus_node.value.elts
            if isinstance(element, ast.Tuple)
            and isinstance(element.elts[0], ast.Constant)
            and element.elts[0].value == "اطلاعات پایه"
        )
        info = ast.literal_eval(info_node.elts[1])
        self.assertEqual(info[-2:], ["اشخاص و طرف‌حساب‌ها", "استعلامات آنلاین"])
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
        finance = ast.literal_eval(finance_node.elts[1])
        self.assertNotIn("استعلامات آنلاین", finance)

    def test_inquiry_is_independently_licensed_not_tied_to_finance(self):
        block = LICENSING.split('"cheque_inquiry": {', 1)[1].split('},', 1)[0]
        self.assertIn('"title": "استعلامات آنلاین"', block)
        self.assertIn('"dependencies": ("core",)', block)
        self.assertIn('"استعلامات آنلاین": "cheque_inquiry"', LICENSING)
        self.assertIn('"استعلامات آنلاین": ("parties.view",)', MAIN)
        self.assertNotIn('"استعلامات آنلاین": ("cashbank.view",)', MAIN)

    def test_commercial_page_uses_module_entitlement_gate(self):
        self.assertIn('if page == "استعلامات آنلاین" and not INQUIRY_MENU_ENABLED:', MAIN)
        self.assertIn('module_policy.allows_page(page, action="view")', MAIN)
        # No unconditional commercial hide based solely on a development flag.
        self.assertNotIn('if page == "استعلامات آنلاین" and not INQUIRY_MENU_ENABLED:\n            return False', MAIN)

    def test_three_inquiry_groups_and_descriptive_identity_labels_exist(self):
        self.assertIn("احراز هویت و تطبیق اطلاعات", SCREEN)
        self.assertIn("استعلامات چک", SCREEN)
        self.assertIn("استعلامات بانکی و اعتبارسنجی", SCREEN)
        self.assertIn('("تطبیق کد ملی و شماره موبایل", "shahkar")', SCREEN)
        self.assertIn('("تطبیق کد ملی و شماره کارت بانکی", "card_match")', SCREEN)
        self.assertIn('("دریافت اطلاعات هویتی ثبت‌شده", "national_identity")', SCREEN)

    def test_real_network_requests_remain_disabled_until_provider_relay_is_ready(self):
        self.assertIn("INQUIRY_OPERATIONS_ENABLED = False", FLAGS)
        self.assertIn('if not INQUIRY_OPERATIONS_ENABLED:', SCREEN)
        guard = SCREEN.split("def run_inquiry(self, operation):", 1)[1].split("def _set_result", 1)[0]
        self.assertIn("هیچ درخواست API ارسال نشد", guard)


if __name__ == "__main__":
    unittest.main()
