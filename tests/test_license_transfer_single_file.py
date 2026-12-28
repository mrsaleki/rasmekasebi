# -*- coding: utf-8 -*-
"""Tests for the simplified, single-file, no-backup device transfer flow."""
import json
import os
import tempfile
import unittest
from unittest import mock

from rasme_shared_core.device_binding import (
    build_bound_activation_request, load_or_create_device_private_key, public_key_details,
)
from rasme_shared_core.license_transfer import (
    LicenseTransferError, create_transfer_package, read_transfer_state,
)
from rasme_shared_core.licensing import LicenseService, LicenseStore, ModuleAccessPolicy, MODULE_CATALOG


class SingleFileLicenseTransferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name
        self.source_data = os.path.join(self.root, "source-data")
        self.target_data = os.path.join(self.root, "target-data")
        self.state_dir = os.path.join(self.root, "machine-license-state")
        os.makedirs(self.source_data)
        os.makedirs(self.target_data)
        self.profile_state_root = os.path.join(self.root, "profile-state-root")
        self.env_patch = mock.patch.dict(os.environ, {
            "ALMAS_TEST_LICENSE_STATE_DIR": self.state_dir,
            "XDG_STATE_HOME": self.profile_state_root,
        })
        self.env_patch.start()
        self.source_device_id = "a" * 64
        self.target_device_id = "b" * 64
        self.organization_id = "ALMAS-ORG-TEST-TRANSFER"
        source_key = load_or_create_device_private_key(self.source_data)
        self.source_key_id, _source_pem = public_key_details(source_key)
        self.base_payload = {
            "license_id": "LIC-SOURCE-CLIENT-TEST",
            "product_id": "rasme_kasebi",
            "organization_id": self.organization_id,
            "customer_name": "مشتری آزمایشی",
            "device_id": self.source_device_id,
            "device_key_id": self.source_key_id,
            "hardware_fingerprint": self.source_device_id,
            "license_type": "perpetual",
            "modules": ["sales"],
            "license_group_id": "c" * 32,
            "device_limit": 1,
            "expires_at": None,
        }
        self.target_request = build_bound_activation_request(
            "rasme_kasebi", self.target_device_id, self.target_data,
            business_name="مشتری آزمایشی", organization_id=self.organization_id,
            app_version="test", device_label="NEW-PC-TEST",
        )
        self.target_request_path = os.path.join(self.root, "target.almasreq")
        with open(self.target_request_path, "w", encoding="utf-8") as handle:
            json.dump(self.target_request, handle, ensure_ascii=False, sort_keys=True)
        self.output_path = os.path.join(self.root, "single-transfer.almasxfer")

    def tearDown(self):
        self.env_patch.stop()
        self.temp.cleanup()

    def test_creates_one_signed_transfer_file_without_any_backup_content_and_locks_source(self):
        result = create_transfer_package(
            self.source_data, self.target_request_path, self.output_path,
            self.base_payload, "rasme_kasebi", self.source_device_id, "test-version",
        )
        self.assertTrue(result["locked"])
        self.assertTrue(os.path.isfile(self.output_path))
        with open(self.output_path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertEqual("ALMAS-LICENSE-TRANSFER-1", manifest["format"])
        self.assertEqual(2, manifest["schema_version"])
        self.assertEqual(self.target_device_id, manifest["target_request"]["device_id"])
        self.assertEqual("NEW-PC-TEST", manifest["target_request"]["device_label"])
        self.assertEqual("NEW-PC-TEST", result["target_device_label"])
        # Verification markers are local parser metadata, never signed request data.
        self.assertNotIn("request_signature_verified", manifest["target_request"])
        self.assertNotIn("backup_name", manifest)
        self.assertNotIn("backup_sha256", manifest)
        self.assertNotIn("backup_size", manifest)
        self.assertNotIn("sqlite", json.dumps(manifest).lower())
        self.assertNotIn("invoice", json.dumps(manifest).lower())
        self.assertNotIn("bot_token", json.dumps(manifest).lower())
        self.assertTrue(os.path.isfile(os.path.join(self.state_dir, "transfer.lock")))
        self.assertIsNotNone(read_transfer_state())
        # The machine lock is outside the normal business-data backup root.
        self.assertFalse(os.path.commonpath([self.source_data, self.state_dir]) == self.source_data)



    def test_successful_transfer_closes_the_current_old_pc_window(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "src" / "rasme_kasebi_persian" / "ui" / "main_window.py").read_text(encoding="utf-8")
        marker = '"انتقال مجوز ثبت شد؛ این رایانه قفل شد"'
        start = source.index(marker)
        end = source.index("webbrowser.open", start)
        block = source[start:end]
        self.assertIn("self.root.destroy()", block)

    def test_lock_falls_back_to_profile_state_when_primary_location_is_not_writable(self):
        real_atomic_write = __import__("rasme_shared_core.license_transfer", fromlist=["_atomic_write"])._atomic_write

        def fail_primary(path, data):
            if os.path.abspath(path).startswith(os.path.abspath(self.state_dir) + os.sep):
                raise PermissionError("simulated ProgramData permission denial")
            return real_atomic_write(path, data)

        with mock.patch("rasme_shared_core.license_transfer._atomic_write", side_effect=fail_primary):
            result = create_transfer_package(
                self.source_data, self.target_request_path, self.output_path,
                self.base_payload, "rasme_kasebi", self.source_device_id, "test-version",
            )
        fallback_lock = os.path.join(self.source_data, ".almas-license-state", "transfer.lock")
        self.assertTrue(result["locked"])
        self.assertTrue(os.path.isfile(fallback_lock))
        state = read_transfer_state(self.source_data)
        self.assertEqual(result["transfer_id"], state["transfer_id"])


    def test_profile_fallback_is_available_when_machine_state_root_cannot_be_resolved(self):
        import rasme_shared_core.license_transfer as transfer_module
        fallback_lock = os.path.join(self.source_data, ".almas-license-state", "transfer.lock")
        with mock.patch("rasme_shared_core.license_transfer._state_path", side_effect=LicenseTransferError("ProgramData unavailable")):
            paths = transfer_module._state_paths(self.source_data)
            profile_lock = os.path.join(
                self.profile_state_root, "AlmasTradingGroup", "RasmeKasebi", "LicenseState", "transfer.lock"
            )
            self.assertEqual([fallback_lock, profile_lock], paths)
            self.assertIsNone(read_transfer_state(self.source_data))


    def test_lock_falls_back_to_profile_state_if_machine_and_data_folders_are_not_writable(self):
        import rasme_shared_core.license_transfer as transfer_module
        real_atomic_write = transfer_module._atomic_write
        data_fallback = os.path.join(self.source_data, ".almas-license-state", "transfer.lock")
        profile_fallback = os.path.join(
            self.profile_state_root, "AlmasTradingGroup", "RasmeKasebi", "LicenseState", "transfer.lock"
        )

        def fail_first_two_paths(path, data):
            normalized = os.path.normcase(os.path.abspath(path))
            if normalized in {
                os.path.normcase(os.path.abspath(os.path.join(self.state_dir, "transfer.lock"))),
                os.path.normcase(os.path.abspath(data_fallback)),
            }:
                raise PermissionError("simulated access denied")
            return real_atomic_write(path, data)

        with mock.patch("rasme_shared_core.license_transfer._atomic_write", side_effect=fail_first_two_paths):
            result = create_transfer_package(
                self.source_data, self.target_request_path, self.output_path,
                self.base_payload, "rasme_kasebi", self.source_device_id, "test-version",
            )
        self.assertTrue(result["locked"])
        self.assertTrue(os.path.isfile(profile_fallback))
        self.assertFalse(os.path.exists(data_fallback))
        state = read_transfer_state(self.source_data)
        self.assertEqual(result["transfer_id"], state["transfer_id"])

    def test_conflicting_primary_and_fallback_locks_fail_closed(self):
        import rasme_shared_core.license_transfer as transfer_module
        os.makedirs(self.state_dir, exist_ok=True)
        os.makedirs(os.path.join(self.source_data, ".almas-license-state"), exist_ok=True)
        first = {
            "format": "ALMAS-TRANSFER-LOCK-2", "schema_version": 1, "status": "locked",
            "transfer_id": "a" * 32, "source_license_id": "LIC-A", "manifest_sha256": "1" * 64,
        }
        second = dict(first, transfer_id="b" * 32, manifest_sha256="2" * 64)
        transfer_module._atomic_write(os.path.join(self.state_dir, "transfer.lock"), transfer_module._encode_state(first))
        transfer_module._atomic_write(
            os.path.join(self.source_data, ".almas-license-state", "transfer.lock"),
            transfer_module._encode_state(second),
        )
        with self.assertRaisesRegex(LicenseTransferError, "دو وضعیت قفل انتقال متفاوت"):
            read_transfer_state(self.source_data)


    def test_computer_that_received_a_replacement_license_can_transfer_again(self):
        """A different destination machine gets its own lock namespace and may later transfer."""
        # First transfer locks PC A and establishes the license-seat move to PC B.
        first_result = create_transfer_package(
            self.source_data, self.target_request_path, self.output_path,
            self.base_payload, "rasme_kasebi", self.source_device_id, "test-version",
        )
        self.assertTrue(first_result["locked"])
        replacement_license = {
            "license_id": "LIC-REPLACEMENT-ON-SECOND-COMPUTER",
            "product_id": "rasme_kasebi",
            "organization_id": self.organization_id,
            "device_id": self.target_device_id,
            "device_key_id": self.target_request["device_key_id"],
            "hardware_fingerprint": self.target_device_id,
            "license_type": "perpetual",
            "modules": ["sales"],
            "license_group_id": "c" * 32,
            "device_limit": 1,
            "expires_at": None,
        }
        third_data = os.path.join(self.root, "third-data")
        os.makedirs(third_data)
        third_device_id = "d" * 64
        third_request = build_bound_activation_request(
            "rasme_kasebi", third_device_id, third_data,
            business_name="مشتری آزمایشی", organization_id=self.organization_id,
            app_version="test",
        )
        third_request_path = os.path.join(self.root, "third.almasreq")
        with open(third_request_path, "w", encoding="utf-8") as handle:
            json.dump(third_request, handle, ensure_ascii=False, sort_keys=True)
        # Simulate the independent ProgramData namespace of the second PC.
        second_pc_state = os.path.join(self.root, "second-computer-state")
        second_output = os.path.join(self.root, "second-transfer.almasxfer")
        with mock.patch.dict(os.environ, {"ALMAS_TEST_LICENSE_STATE_DIR": second_pc_state}):
            result = create_transfer_package(
                self.target_data, third_request_path, second_output,
                replacement_license, "rasme_kasebi", self.target_device_id, "test-version",
            )
            self.assertTrue(result["locked"])
            self.assertEqual(result["transfer_id"], read_transfer_state(self.target_data)["transfer_id"])
        # The first PC remains independently locked by its own transfer record.
        with mock.patch.dict(os.environ, {"ALMAS_TEST_LICENSE_STATE_DIR": self.state_dir}):
            self.assertIsNotNone(read_transfer_state(self.source_data))


    def test_legacy_base_license_uses_existing_dpapi_key_without_generating_or_copying_a_key(self):
        from rasme_shared_core.device_binding import _KEY_PLAINTEXT_MAGIC
        profile_key_path = os.path.join(self.source_data, "almas_device_signing_key.dat")
        # The active data profile intentionally has no key, matching the user's
        # audited split profile. The existing key is in the old Stage496 folder.
        old_key_dir = os.path.join(self.root, "DEV_TEST_DATA_STAGE496")
        os.makedirs(old_key_dir)
        key_path = os.path.join(old_key_dir, "almas_device_signing_key.dat")
        os.replace(profile_key_path, key_path)
        # The test environment is non-Windows; the plaintext test envelope lets
        # us exercise the no-create path without calling Windows DPAPI.
        with open(key_path, "rb") as stream:
            existing_key_bytes = stream.read()
        legacy_payload = dict(self.base_payload)
        legacy_payload.pop("device_key_id")
        legacy_payload.pop("hardware_fingerprint")
        with mock.patch("rasme_shared_core.license_transfer._existing_source_key_candidates", return_value=[key_path]):
            result = create_transfer_package(
                self.source_data, self.target_request_path, self.output_path,
                legacy_payload, "rasme_kasebi", self.source_device_id, "test-version",
            )
        self.assertTrue(result["locked"])
        with open(self.output_path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertEqual("legacy_hardware", manifest["source_binding_mode"])
        self.assertEqual(self.source_device_id, manifest["hardware_fingerprint"])
        self.assertEqual(self.source_key_id, manifest["source_device_key_id"])
        self.assertEqual("almas_device_signing_key.dat", manifest["source_key_location"])
        with open(key_path, "rb") as stream:
            self.assertEqual(existing_key_bytes, stream.read())
        self.assertTrue(os.path.isfile(key_path))
        self.assertFalse(os.path.exists(profile_key_path))

    def test_transfer_never_creates_a_new_key_when_existing_key_is_missing(self):
        key_path = os.path.join(self.source_data, "almas_device_signing_key.dat")
        os.remove(key_path)
        legacy_payload = dict(self.base_payload)
        legacy_payload.pop("device_key_id")
        legacy_payload.pop("hardware_fingerprint")
        with mock.patch("rasme_shared_core.license_transfer._existing_source_key_candidates", return_value=[]):
            with self.assertRaisesRegex(LicenseTransferError, "کلید خصوصی دستگاهِ قبلی"):
                create_transfer_package(
                    self.source_data, self.target_request_path, self.output_path,
                    legacy_payload, "rasme_kasebi", self.source_device_id, "test-version",
                )
        self.assertFalse(os.path.exists(key_path))
        self.assertFalse(os.path.exists(self.output_path))
        self.assertIsNone(read_transfer_state())

    def test_partially_bound_source_license_is_rejected(self):
        partial = dict(self.base_payload)
        partial.pop("hardware_fingerprint")
        with self.assertRaisesRegex(LicenseTransferError, "فقط بخشی از هویت دستگاه"):
            create_transfer_package(
                self.source_data, self.target_request_path, self.output_path,
                partial, "rasme_kasebi", self.source_device_id, "test-version",
            )
        self.assertFalse(os.path.exists(self.output_path))
        self.assertIsNone(read_transfer_state())

    def test_transfer_rejects_source_license_without_canonical_business_identity(self):
        incomplete_source_license = dict(self.base_payload, organization_id="")
        with self.assertRaisesRegex(LicenseTransferError, "مجوز اصلی شناسهٔ ثابت کسب‌وکار ندارد"):
            create_transfer_package(
                self.source_data, self.target_request_path, self.output_path,
                incomplete_source_license, "rasme_kasebi", self.source_device_id, "test-version",
            )
        self.assertFalse(os.path.exists(self.output_path))
        self.assertIsNone(read_transfer_state())

    def test_second_transfer_attempt_is_rejected_after_source_lock(self):
        create_transfer_package(
            self.source_data, self.target_request_path, self.output_path,
            self.base_payload, "rasme_kasebi", self.source_device_id, "test-version",
        )
        second = os.path.join(self.root, "second.almasxfer")
        with self.assertRaisesRegex(LicenseTransferError, "قبلاً قفل انتقال"):
            create_transfer_package(
                self.source_data, self.target_request_path, second,
                self.base_payload, "rasme_kasebi", self.source_device_id, "test-version",
            )
        self.assertFalse(os.path.exists(second))

    def test_transfer_accepts_different_destination_store_name_and_profile_identity(self):
        # A destination may be another branch/store owned by the same license
        # holder. Its editable business profile is not the ownership authority.
        second_store_request = build_bound_activation_request(
            "rasme_kasebi", self.target_device_id, os.path.join(self.root, "second-store-target"),
            business_name="مغازه دوم با نام تجاری متفاوت", organization_id=None,
            app_version="test",
        )
        second_store_path = os.path.join(self.root, "second-store.almasreq")
        with open(second_store_path, "w", encoding="utf-8") as handle:
            json.dump(second_store_request, handle, ensure_ascii=False, sort_keys=True)

        result = create_transfer_package(
            self.source_data, second_store_path, self.output_path,
            self.base_payload, "rasme_kasebi", self.source_device_id, "test-version",
        )
        self.assertTrue(result["locked"])
        with open(self.output_path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        self.assertEqual(self.organization_id, manifest["organization_id"])
        self.assertIsNone(manifest["target_request"]["organization_id"])
        self.assertEqual("مغازه دوم با نام تجاری متفاوت", manifest["target_request"]["business_name"])
        self.assertTrue(os.path.isfile(os.path.join(self.state_dir, "transfer.lock")))

    def test_lock_write_failure_removes_uncommitted_transfer_file(self):
        with mock.patch(
            "rasme_shared_core.license_transfer._write_transfer_state",
            side_effect=LicenseTransferError("simulated lock write failure"),
        ):
            with self.assertRaisesRegex(LicenseTransferError, "پروندهٔ خروجی قابل استفاده نیست"):
                create_transfer_package(
                    self.source_data, self.target_request_path, self.output_path,
                    self.base_payload, "rasme_kasebi", self.source_device_id, "test-version",
                )
        self.assertFalse(os.path.exists(self.output_path))
        self.assertIsNone(read_transfer_state())

    def test_persisted_transfer_lock_keeps_core_read_only_and_disables_commercial_modules(self):
        create_transfer_package(
            self.source_data, self.target_request_path, self.output_path,
            self.base_payload, "rasme_kasebi", self.source_device_id, "test-version",
        )
        license_store_path = os.path.join(self.source_data, "product_license.json")
        store = LicenseStore(license_store_path)
        service = LicenseService("rasme_kasebi", self.source_device_id, store, public_key=None, enforcement_enabled=False)
        evaluation = service.evaluate(refresh=True)
        self.assertEqual("transfer_locked", evaluation.status)
        self.assertEqual("readonly", evaluation.module_state("core"))
        self.assertTrue(evaluation.allows("core", "view"))
        self.assertFalse(evaluation.allows("core", "write"))
        self.assertTrue(evaluation.allows_menu_module("core", "backup_export"))
        for module in MODULE_CATALOG:
            if module == "core":
                continue
            self.assertEqual("disabled", evaluation.module_state(module), module)
            self.assertFalse(evaluation.allows(module, "view"), module)
            self.assertFalse(evaluation.allows_menu_module(module, "export"), module)
        policy = ModuleAccessPolicy(
            service, enforcement_enabled=False,
            development_test_modules=tuple(code for code in MODULE_CATALOG if code != "core"),
            development_ui_preview_all_modules=True,
        )
        self.assertTrue(policy.allows_module("core", "view"))
        self.assertFalse(policy.allows_module("core", "write"))
        for module in MODULE_CATALOG:
            if module == "core":
                continue
            self.assertFalse(policy.allows_module(module, "view"), module)
            self.assertFalse(policy.allows_module(module, "write"), module)
            self.assertFalse(policy.allows_purchased_module(module, "backup_export"), module)


if __name__ == "__main__":
    unittest.main()
