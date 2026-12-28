import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from almas_service.support_context import (  # noqa: E402
    CONTEXT_SCHEMA,
    build_bale_share_link,
    build_support_context,
    render_support_context,
)


class SupportContextTests(unittest.TestCase):
    def setUp(self):
        self.context = build_support_context(
            software_version="0.17.314",
            business_name="بنکداری نمونه",
            login_username="manager",
            login_display_name="مدیر فروش",
            license_type="perpetual",
            license_status="active",
            license_expiry_jalali="بدون انقضا",
            modules=[{"title": "فروش", "state": "active"}],
            created_at="2026-12-21T00:00:00+00:00",
            user_approved=True,
        )

    def test_context_has_expected_identity_and_license_fields(self):
        self.assertEqual(self.context["schema"], CONTEXT_SCHEMA)
        self.assertEqual(self.context["business_name"], "بنکداری نمونه")
        self.assertEqual(self.context["login_username"], "manager")
        self.assertEqual(self.context["license_type"], "دائمی")
        self.assertEqual(self.context["license_status"], "فعال")

    def test_private_fields_are_not_created(self):
        forbidden = {
            "device_fingerprint", "data_directory", "database_path", "database",
            "password", "bot_token", "private_key", "license_file", "bank_account",
        }
        self.assertTrue(forbidden.isdisjoint(self.context.keys()))

    def test_user_approval_is_required_before_context_creation(self):
        with self.assertRaises(ValueError):
            build_support_context(
                software_version="0.17.314",
                business_name="بنکداری نمونه",
                login_username="manager",
            )
        broken = dict(self.context)
        broken["user_approved"] = False
        with self.assertRaises(ValueError):
            render_support_context(broken)

    def test_rendered_context_does_not_leak_local_paths(self):
        rendered = render_support_context(self.context)
        self.assertIn("نام مشتری/بنگاه: بنکداری نمونه", rendered)
        self.assertIn("نام کاربری درخواست‌دهنده: manager", rendered)
        self.assertNotIn("device_fingerprint", rendered)
        self.assertNotIn("data_directory", rendered)

    def test_bale_share_link_contains_bot_and_context(self):
        link = build_bale_share_link(self.context)
        self.assertTrue(link.startswith("https://ble.ir/share?"))
        self.assertIn("almas_servicebot", link)
        self.assertIn("%D9%86%D8%A7%D9%85", link)

    def test_invalid_bot_username_is_rejected(self):
        with self.assertRaises(ValueError):
            build_bale_share_link(self.context, "Bad Name!")


if __name__ == "__main__":
    unittest.main()
