# -*- coding: utf-8 -*-
"""Regression tests for provider-neutral inquiry screens in Stage527."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
UI_FILES = (
    ROOT / "src/rasme_kasebi_persian/ui/cheque_inquiry_screen.py",
    ROOT / "src/rasme_kasebi_persian/ui/identity_verification_settings.py",
    ROOT / "src/rasme_kasebi_persian/ui/main_window.py",
    ROOT / "src/rasme_kasebi_persian/ui/party_management_screen.py",
    ROOT / "src/rasme_kasebi_persian/ui/language_style.py",
    ROOT / "src/rasme_kasebi_persian/ui/language_static_messages.py",
    ROOT / "src/rasme_shared_core/identity_verification.py",
    ROOT / "src/rasme_shared_core/zohal_inquiries.py",
    ROOT / "support_service/local_fallback/knowledge_base/articles/002-08_inquiries.txt",
    ROOT / "support_service/local_fallback/knowledge_base/menu_catalog.json",
)


class Stage527ProviderNeutralInquiryTests(unittest.TestCase):
    def test_customer_facing_ui_does_not_expose_provider_brand(self):
        for path in UI_FILES:
            with self.subTest(path=path.name):
                content = path.read_text(encoding="utf-8")
                self.assertNotIn("زحل", content)
                self.assertNotIn("احرازینو", content)

    def test_inquiry_screen_uses_brand_neutral_labels(self):
        screen = UI_FILES[0].read_text(encoding="utf-8")
        self.assertIn("اتصال به سامانهٔ استعلام", screen)
        self.assertIn("کلید دسترسی سامانه", screen)
        self.assertIn("استعلام آنلاین", screen)

    def test_developer_profile_keeps_documented_identity_controls_clickable(self):
        screen = UI_FILES[0].read_text(encoding="utf-8")
        self.assertIn("from rasme_kasebi_persian.build_policy import DEVELOPMENT_ALL_MODULES_OPEN", screen)
        self.assertIn("(self.preview_only and not DEVELOPMENT_ALL_MODULES_OPEN) or operation in self.pending_api_operations", screen)

    def test_help_article_matches_top_level_menu_and_current_capabilities(self):
        article = UI_FILES[8].read_text(encoding="utf-8")
        catalog = UI_FILES[9].read_text(encoding="utf-8")
        self.assertIn("منوی اصلی ← اطلاعات پایه ← استعلامات آنلاین", article)
        self.assertIn("سه گروه", article)
        self.assertIn("تطبیق کد ملی و شماره موبایل", article)
        self.assertIn("تطبیق کد ملی و شماره کارت بانکی", article)
        self.assertIn("درخواست واقعی شبکه تا تکمیل درگاه مرکزی خدمات استعلام ارسال نمی‌شود", article)
        self.assertIn('"title": "استعلامات آنلاین"', catalog)
        self.assertNotIn("منوی اصلی ← امور مالی ← استعلام‌های چک صیادی", article)

    def test_real_network_requests_remain_disabled_until_provider_relay_is_ready(self):
        flags = (ROOT / "src/rasme_kasebi_persian/feature_flags.py").read_text(encoding="utf-8")
        screen = UI_FILES[0].read_text(encoding="utf-8")
        self.assertIn("INQUIRY_OPERATIONS_ENABLED = False", flags)
        guard = screen.split("def run_inquiry(self, operation):", 1)[1].split("def _set_result", 1)[0]
        self.assertIn("if not INQUIRY_OPERATIONS_ENABLED:", guard)
        self.assertIn("هیچ درخواست API ارسال نشد", guard)


if __name__ == "__main__":
    unittest.main()
