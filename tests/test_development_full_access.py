# -*- coding: utf-8 -*-
"""Tests for the isolated, no-license developer access profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

from rasme_shared_core.licensing import (
    MODULE_CATALOG, ModuleAccessPolicy, LicenseService, LicenseStore,
)

ROOT = Path(__file__).resolve().parents[1]


class DevelopmentFullAccessTests(unittest.TestCase):
    def _policy_subprocess(self, data_dir, preview="1"):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        env["RASME_KASEBI_DATA_DIR"] = str(data_dir)
        env["RASME_DEVELOPMENT_UI_PREVIEW_ALL_MODULES"] = preview
        env.pop("RASME_DEVELOPMENT_BALE_LIVE_TEST", None)
        script = (
            "import json; "
            "from rasme_kasebi_persian import build_policy as p; "
            "print(json.dumps({k:getattr(p,k) for k in ("
            "'DEVELOPMENT_UI_PREVIEW_ALL_MODULES','DEVELOPMENT_ALL_MODULES_OPEN',"
            "'DEVELOPMENT_PAID_MODULES_OPEN','DEVELOPMENT_INDEPENDENT_MODULES_OPEN',"
            "'LICENSE_ENFORCEMENT_ENABLED','DEVELOPMENT_OWNER_FULL_ACCESS',"
            "'DEVELOPMENT_BALE_LIVE_TEST')}))"
        )
        output = subprocess.check_output([sys.executable, "-c", script], cwd=str(ROOT), env=env)
        return json.loads(output.decode("utf-8"))

    def test_exact_project_local_profile_opens_all_entitlements_without_license(self):
        profile = ROOT / "DEV_TEST_DATA_STAGE395"
        values = self._policy_subprocess(profile)
        self.assertTrue(values["DEVELOPMENT_UI_PREVIEW_ALL_MODULES"])
        self.assertTrue(values["DEVELOPMENT_ALL_MODULES_OPEN"])
        self.assertTrue(values["DEVELOPMENT_PAID_MODULES_OPEN"])
        self.assertTrue(values["DEVELOPMENT_INDEPENDENT_MODULES_OPEN"])
        self.assertFalse(values["LICENSE_ENFORCEMENT_ENABLED"])
        self.assertTrue(values["DEVELOPMENT_OWNER_FULL_ACCESS"])
        self.assertFalse(values["DEVELOPMENT_BALE_LIVE_TEST"])

    def test_arbitrary_data_directory_does_not_activate_developer_bypass(self):
        values = self._policy_subprocess(ROOT / "customer-data")
        self.assertFalse(values["DEVELOPMENT_UI_PREVIEW_ALL_MODULES"])
        self.assertFalse(values["DEVELOPMENT_ALL_MODULES_OPEN"])
        self.assertFalse(values["DEVELOPMENT_PAID_MODULES_OPEN"])
        self.assertFalse(values["DEVELOPMENT_INDEPENDENT_MODULES_OPEN"])
        self.assertTrue(values["LICENSE_ENFORCEMENT_ENABLED"])
        self.assertFalse(values["DEVELOPMENT_OWNER_FULL_ACCESS"])

    def test_missing_preview_switch_does_not_activate_developer_bypass(self):
        values = self._policy_subprocess(ROOT / "DEV_TEST_DATA_STAGE395", preview="0")
        self.assertFalse(values["DEVELOPMENT_ALL_MODULES_OPEN"])
        self.assertTrue(values["LICENSE_ENFORCEMENT_ENABLED"])

    def test_all_catalog_modules_are_unlocked_without_a_license_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp_dir:
            service = LicenseService(
                "rasme_kasebi", "test-device",
                LicenseStore(str(Path(temp_dir) / "product_license.json")),
                public_key=None,
                enforcement_enabled=False,
                development_independent_modules_open=True,
            )
            policy = ModuleAccessPolicy(
                license_service=service,
                enforcement_enabled=False,
                development_independent_modules_open=True,
                strict_signed_modules=(),
                development_ui_preview_all_modules=True,
            )
            self.assertFalse(Path(service.store.path).exists())
            for module_code in MODULE_CATALOG:
                with self.subTest(module=module_code):
                    self.assertEqual(policy.module_state(module_code), "active")
                    self.assertTrue(policy.allows_module(module_code, "view"))
                    self.assertTrue(policy.allows_module(module_code, "write"))
                    self.assertTrue(policy.allows_purchased_module(module_code, "view"))
                    self.assertTrue(policy.allows_purchased_module(module_code, "write"))


    def test_isolated_build_policy_and_license_service_unlock_entire_catalog(self):
        script = r"""import json, tempfile
from pathlib import Path
from rasme_kasebi_persian import build_policy as p
from rasme_shared_core.licensing import MODULE_CATALOG, LicenseService, LicenseStore, ModuleAccessPolicy
with tempfile.TemporaryDirectory() as d:
    service = LicenseService(
        p.PRODUCT_ID, "dev-device", LicenseStore(str(Path(d) / "product_license.json")),
        public_key=p.LICENSE_PUBLIC_KEY,
        enforcement_enabled=p.LICENSE_ENFORCEMENT_ENABLED,
        development_independent_modules_open=p.DEVELOPMENT_INDEPENDENT_MODULES_OPEN,
    )
    policy = ModuleAccessPolicy(
        service,
        enforcement_enabled=p.LICENSE_ENFORCEMENT_ENABLED,
        development_independent_modules_open=p.DEVELOPMENT_INDEPENDENT_MODULES_OPEN,
        strict_signed_modules=(() if p.DEVELOPMENT_ALL_MODULES_OPEN else
            ("almas_connect", "bale", "identity_verification", "customer_club")),
        development_test_modules=p.DEVELOPMENT_TEST_MODULES,
        development_ui_preview_all_modules=p.DEVELOPMENT_UI_PREVIEW_ALL_MODULES,
        development_live_bale_test=p.DEVELOPMENT_BALE_LIVE_TEST,
    )
    results = {code: policy.allows_module(code, "write") for code in MODULE_CATALOG}
    print(json.dumps({"enabled": p.DEVELOPMENT_ALL_MODULES_OPEN, "modules": results,
                      "license_file_exists": Path(service.store.path).exists()}))
"""
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        env["RASME_KASEBI_DATA_DIR"] = str(ROOT / "DEV_TEST_DATA_STAGE395")
        env["RASME_DEVELOPMENT_UI_PREVIEW_ALL_MODULES"] = "1"
        env.pop("RASME_DEVELOPMENT_BALE_LIVE_TEST", None)
        output = subprocess.check_output([sys.executable, "-c", script], cwd=str(ROOT), env=env)
        result = json.loads(output.decode("utf-8"))
        self.assertTrue(result["enabled"])
        self.assertTrue(all(result["modules"].values()), result["modules"])
        self.assertFalse(result["license_file_exists"])

    def test_transfer_lock_still_takes_precedence_over_developer_unlock(self):
        class TransferLockedService(object):
            def evaluate(self, refresh=False):
                class Evaluation(object):
                    status = "transfer_locked"
                return Evaluation()
        policy = ModuleAccessPolicy(
            license_service=TransferLockedService(),
            enforcement_enabled=False,
            development_independent_modules_open=True,
            strict_signed_modules=(),
            development_ui_preview_all_modules=True,
        )
        self.assertFalse(policy.allows_module("sales", "write"))
        self.assertTrue(policy.allows_module("core", "read"))

    def test_app_controller_removes_strict_addon_gates_only_in_full_dev_profile(self):
        source = (ROOT / "src/rasme_kasebi_persian/application/app_controller.py").read_text(encoding="utf-8")
        self.assertIn("DEVELOPMENT_ALL_MODULES_OPEN", source)
        self.assertIn('() if DEVELOPMENT_ALL_MODULES_OPEN else', source)
        self.assertIn('("almas_connect", "bale", "identity_verification", "customer_club")', source)

    def test_developer_launcher_uses_only_project_local_test_profile(self):
        launcher = (ROOT / "RUN_RASME_DEVELOPER.bat").read_text(encoding="utf-8-sig")
        self.assertIn('set "RASME_KASEBI_DATA_DIR=%APP_ROOT%\\DEV_TEST_DATA_STAGE395"', launcher)
        self.assertIn('set "RASME_DEVELOPMENT_UI_PREVIEW_ALL_MODULES=1"', launcher)
        self.assertIn('set "RASME_DEVELOPMENT_BALE_LIVE_TEST=0"', launcher)
        self.assertIn('call "%APP_ROOT%\\RUN_RASME.bat" %*', launcher)

    def test_owner_gets_temporary_full_rbac_only_in_development_profile(self):
        from rasme_kasebi_persian.application import app_controller
        from rasme_shared_core.identity.permissions import ALL_PERMISSION_CODES
        owner = {"is_system_owner": True, "permissions": ("dashboard.view",)}
        ordinary_user = {"is_system_owner": False, "permissions": ("dashboard.view",)}
        with mock.patch.object(app_controller, "DEVELOPMENT_OWNER_FULL_ACCESS", True):
            owner_result = app_controller.ApplicationController._apply_development_owner_access(owner)
            user_result = app_controller.ApplicationController._apply_development_owner_access(ordinary_user)
        self.assertEqual(set(owner_result["permissions"]), set(ALL_PERMISSION_CODES))
        self.assertTrue(owner_result["development_owner_access_override"])
        self.assertEqual(user_result["permissions"], ordinary_user["permissions"])
        self.assertFalse(user_result["development_owner_access_override"])

    def test_commercial_build_channel_disables_all_developer_unlocks_even_with_dev_env(self):
        policy_path = ROOT / "src/rasme_kasebi_persian/build_policy.py"
        source = policy_path.read_text(encoding="utf-8")
        self.assertEqual(source.count('BUILD_CHANNEL = "development"'), 1)
        commercial_source = source.replace(
            'BUILD_CHANNEL = "development"', 'BUILD_CHANNEL = "commercial"', 1,
        )
        namespace = {"__file__": str(policy_path), "__name__": "commercial_build_policy_test"}
        env = os.environ.copy()
        env["RASME_KASEBI_DATA_DIR"] = str(ROOT / "DEV_TEST_DATA_STAGE395")
        env["RASME_DEVELOPMENT_UI_PREVIEW_ALL_MODULES"] = "1"
        env["RASME_DEVELOPMENT_BALE_LIVE_TEST"] = "1"
        with mock.patch.dict(os.environ, env, clear=True):
            exec(compile(commercial_source, str(policy_path), "exec"), namespace)
        self.assertFalse(namespace["DEVELOPMENT_UI_PREVIEW_ALL_MODULES"])
        self.assertFalse(namespace["DEVELOPMENT_ALL_MODULES_OPEN"])
        self.assertFalse(namespace["DEVELOPMENT_PAID_MODULES_OPEN"])
        self.assertFalse(namespace["DEVELOPMENT_INDEPENDENT_MODULES_OPEN"])
        self.assertTrue(namespace["LICENSE_ENFORCEMENT_ENABLED"])
        self.assertFalse(namespace["DEVELOPMENT_OWNER_FULL_ACCESS"])
        self.assertFalse(namespace["DEVELOPMENT_BALE_LIVE_TEST"])

    def test_commercial_release_builder_removes_developer_launcher_and_isolated_data(self):
        script = (ROOT / "BUILD_WINDOWS_RELEASE.ps1").read_text(encoding="utf-8-sig")
        self.assertIn('BUILD_CHANNEL = "commercial"', script)
        self.assertIn('"RUN_RASME_DEVELOPER.bat", "DEVELOPER_MODE_README_FA.md"', script)
        self.assertIn('Remove-Item -LiteralPath $developerArtifactPath -Force', script)
        self.assertIn('"DEV_TEST_DATA_STAGE395"', script)


if __name__ == "__main__":
    unittest.main()
