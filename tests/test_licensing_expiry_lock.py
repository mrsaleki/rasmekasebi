# -*- coding: utf-8 -*-
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from rasme_shared_core.licensing import (
    LicenseBundleEvaluator, LicenseEvaluation, LicenseService, LicenseStore,
    LicenseStateError, ModuleAccessPolicy,
)


class FakeVerifier(object):
    def __init__(self, payloads, now):
        self.payloads = payloads
        self._now = now
    def verify_token(self, token):
        return dict(self.payloads[token])
    def clock(self):
        return self._now


class LicenseExpiryLockTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)

    def _payload(self, license_id, license_type, modules, expires_at, base_license_id=None):
        return {
            "license_id": license_id,
            "license_type": license_type,
            "modules": list(modules),
            "expires_at": expires_at,
            "organization_id": "org-test",
            "device_id": "device-test",
            "base_license_id": base_license_id,
        }

    def test_expired_base_disables_product_modules_but_keeps_core_for_renewal(self):
        payload = self._payload(
            "base-1", "trial", ["catalog", "sales"],
            (self.now - timedelta(seconds=1)).isoformat(),
        )
        evaluation = LicenseBundleEvaluator(FakeVerifier({"expired-token": payload}, self.now)).evaluate(["expired-token"])
        self.assertEqual(evaluation.status, "expired_locked")
        self.assertEqual(evaluation.module_state("catalog"), "disabled")
        self.assertEqual(evaluation.module_state("sales"), "disabled")
        self.assertFalse(evaluation.allows_menu_module("catalog", "view"))
        self.assertTrue(evaluation.allows_menu_module("core", "view"))

    def test_subscription_license_exposes_ceil_days_remaining(self):
        expiry = self.now + timedelta(days=2, hours=1)
        payload = self._payload("annual-1", "subscription", ["sales"], expiry.isoformat())
        evaluation = LicenseBundleEvaluator(FakeVerifier({"annual-token": payload}, self.now)).evaluate(["annual-token"])
        self.assertEqual(evaluation.days_remaining, 3)

    def test_expired_subscription_reports_zero_days_remaining(self):
        expiry = self.now - timedelta(seconds=1)
        payload = self._payload("annual-expired", "subscription", ["sales"], expiry.isoformat())
        evaluation = LicenseBundleEvaluator(FakeVerifier({"expired-token": payload}, self.now)).evaluate(["expired-token"])
        self.assertEqual(evaluation.days_remaining, 0)

    def test_perpetual_license_has_no_remaining_day_count(self):
        payload = self._payload("perpetual-1", "perpetual", ["sales"], None)
        evaluation = LicenseBundleEvaluator(FakeVerifier({"perpetual-token": payload}, self.now)).evaluate(["perpetual-token"])
        self.assertIsNone(evaluation.days_remaining)

    def test_expired_addon_does_not_disable_still_valid_base_modules(self):
        base = self._payload("base-2", "perpetual", ["catalog", "sales"], None)
        addon = self._payload(
            "addon-1", "addon", ["bale"],
            (self.now - timedelta(seconds=1)).isoformat(), "base-2",
        )
        verifier = FakeVerifier({"base": base, "addon": addon}, self.now)
        evaluation = LicenseBundleEvaluator(verifier).evaluate(["base", "addon"])
        self.assertEqual(evaluation.status, "partially_expired_locked")
        self.assertTrue(evaluation.allows("sales", "write"))
        self.assertFalse(evaluation.allows_menu_module("bale", "view"))

    def test_activation_rejects_already_expired_token(self):
        payload = self._payload(
            "base-3", "trial", ["catalog"],
            (self.now - timedelta(seconds=1)).isoformat(),
        )
        class InstallVerifier(object):
            def __init__(self, *args, **kwargs): pass
            def verify_token(self, token): return dict(payload)
        with tempfile.TemporaryDirectory() as temp_dir:
            store = LicenseStore(str(Path(temp_dir) / "product_license.json"))
            service = LicenseService(
                "rasme_kasebi", "device-test", store, public_key={"test": True},
                enforcement_enabled=True, clock=lambda: self.now,
            )
            with mock.patch("rasme_shared_core.licensing.LicenseVerifier", InstallVerifier):
                with self.assertRaises(LicenseStateError):
                    service.install_token("expired-token")
            self.assertFalse(Path(store.path).exists())

    def test_cached_evaluation_is_refreshed_at_exact_expiry_boundary(self):
        expiry = self.now + timedelta(seconds=5)
        state = {"now": self.now, "calls": 0}

        class FakeStore(object):
            def read_tokens(self): return ["signed-token"]

        class FakeVerifier(object):
            def __init__(self, *args, **kwargs): pass
            def clock(self): return state["now"]

        class FakeEvaluator(object):
            def __init__(self, verifier): self.verifier = verifier
            def evaluate(self, tokens):
                state["calls"] += 1
                if self.verifier.clock() < expiry:
                    return LicenseEvaluation("active", {"core": "active", "sales": "active"},
                                             expires_at=expiry.isoformat(), next_expiry_at=expiry)
                return LicenseEvaluation("expired_locked", {"core": "active", "sales": "disabled"})

        service = LicenseService(
            "rasme_kasebi", "device-test", FakeStore(), public_key={"test": True},
            enforcement_enabled=True, clock=lambda: state["now"],
        )
        with mock.patch("rasme_shared_core.licensing.LicenseVerifier", FakeVerifier), \
             mock.patch("rasme_shared_core.licensing.LicenseBundleEvaluator", FakeEvaluator):
            self.assertEqual(service.evaluate().status, "active")
            state["now"] = self.now + timedelta(seconds=4)
            self.assertEqual(service.evaluate().status, "active")
            self.assertEqual(state["calls"], 1)
            state["now"] = expiry
            self.assertEqual(service.evaluate().status, "expired_locked")
            self.assertEqual(state["calls"], 2)

    def test_expired_license_overrides_development_menu_and_test_grants(self):
        class ExpiredService(object):
            def evaluate(self, refresh=False):
                class Evaluation(object):
                    status = "expired_locked"
                    def module_state(self, code): return "disabled" if code != "core" else "active"
                    def allows(self, code, action): return False if code != "core" else True
                    def allows_menu_module(self, code, action): return False if code != "core" else True
                return Evaluation()
        policy = ModuleAccessPolicy(
            ExpiredService(), enforcement_enabled=True,
            development_test_modules=("catalog", "bank_reconciliation"),
            development_ui_preview_all_modules=True,
        )
        self.assertEqual(policy.module_state("catalog"), "disabled")
        self.assertFalse(policy.allows_module("catalog", "write"))
        self.assertFalse(policy.allows_purchased_module("bank_reconciliation", "view"))
        self.assertFalse(policy.allows_page("اشخاص و طرف‌حساب‌ها", "view"))


if __name__ == "__main__":
    unittest.main()
