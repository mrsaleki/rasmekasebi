# -*- coding: utf-8 -*-
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class QtSupportContextContractTests(unittest.TestCase):
    def test_qt_about_page_exposes_automatic_support_send(self):
        source = (ROOT / "src/rasme_kasebi_persian/qt_ui/about_screen.py").read_text(encoding="utf-8")
        self.assertIn("ارسال خودکار مشخصات به پشتیبانی", source)
        self.assertIn("def send_support_context(self)", source)
        self.assertIn("request_support_context_link(context)", source)
        self.assertIn("support_context_connect_command(start_url)", source)
        self.assertIn("_support_signals.finished.connect(self._finish_support_context)", source)

    def test_qt_dashboard_passes_live_support_context_services(self):
        source = (ROOT / "src/rasme_kasebi_persian/qt_ui/dashboard.py").read_text(encoding="utf-8")
        self.assertIn("license_service=None", source)
        self.assertIn("business_profile_service=None", source)
        self.assertIn('current_user_login=""', source)
        self.assertIn("license_service=self.license_service", source)
        self.assertIn("business_profile_service=self.business_profile_service", source)
        self.assertIn("current_user_login=self.current_user_login", source)

    def test_qt_send_requires_explicit_consent(self):
        source = (ROOT / "src/rasme_kasebi_persian/qt_ui/about_screen.py").read_text(encoding="utf-8")
        self.assertIn("با ارسال این اطلاعات موافق هستید؟", source)
        self.assertIn("if answer != MESSAGE_YES:", source)


if __name__ == "__main__":
    unittest.main()
