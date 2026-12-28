# -*- coding: utf-8 -*-
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from rasme_shared_core.issuer_key_bridge import load_development_issuer_keys
from rasme_shared_core.licensing import (
    ISSUER_TOKEN_PREFIX,
    LicenseSignatureError,
    _select_license_public_key,
)

APP_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
TOOL_PATH = os.path.join(APP_ROOT, "tools", "install_issuer_public_keyring_for_test.py")
_spec = importlib.util.spec_from_file_location("almas_install_test_keyring", TOOL_PATH)
installer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(installer)


def _ring_with_key(existing=None):
    private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    public = private.public_key()
    pem = public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode("ascii")
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(der).hexdigest()[:24]
    keys = list(existing or []) + [{"key_id": key_id, "status": "active", "public_key_pem": pem}]
    for key in keys:
        if key["key_id"] != key_id:
            key["status"] = "verify_only"
    return {"format_version": 1, "algorithm": "RSA-PSS-SHA256", "active_key_id": key_id, "keys": keys}, key_id


class IssuerKeyRingInstallTests(unittest.TestCase):
    def test_find_import_root_finds_standard_src_layout(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src")
            os.makedirs(os.path.join(src, "rasme_kasebi_persian"))
            os.makedirs(os.path.join(src, "rasme_shared_core"))
            open(os.path.join(src, "rasme_kasebi_persian", "build_policy.py"), "w").close()
            open(os.path.join(src, "rasme_shared_core", "issuer_key_bridge.py"), "w").close()
            self.assertEqual(installer._find_import_root(td, td), src)

    def test_find_import_root_finds_one_nested_source_checkout(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "app", "src")
            os.makedirs(os.path.join(src, "rasme_kasebi_persian"))
            os.makedirs(os.path.join(src, "rasme_shared_core"))
            open(os.path.join(src, "rasme_kasebi_persian", "build_policy.py"), "w").close()
            open(os.path.join(src, "rasme_shared_core", "issuer_key_bridge.py"), "w").close()
            self.assertEqual(installer._find_import_root(td, td), src)

    def test_find_import_root_reports_actionable_error_if_source_is_missing(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(ImportError, "سورس کامل رسم کاسبی پیدا نشد"):
                installer._find_import_root(td, td)

    def test_mismatch_message_in_development_identifies_both_ids(self):
        with mock.patch.dict(os.environ, {"ALMAS_LICENSE_ISSUER_DEVELOPMENT_LINK": "1"}):
            with self.assertRaises(LicenseSignatureError) as caught:
                _select_license_public_key({"key_id": "embedded-key-id"}, "license-key-id", ISSUER_TOKEN_PREFIX)
        self.assertIn("embedded-key-id", str(caught.exception))
        self.assertIn("license-key-id", str(caught.exception))
        self.assertIn("INSTALL_ISSUER_PUBLIC_KEYRING_FOR_TEST.bat", str(caught.exception))

    def test_mismatch_message_in_commercial_context_does_not_suggest_raw_ring_import(self):
        with mock.patch.dict(os.environ, {"ALMAS_LICENSE_ISSUER_DEVELOPMENT_LINK": "0"}):
            with self.assertRaises(LicenseSignatureError) as caught:
                _select_license_public_key({"key_id": "embedded-key-id"}, "license-key-id", ISSUER_TOKEN_PREFIX)
        self.assertIn("embedded-key-id", str(caught.exception))
        self.assertIn("license-key-id", str(caught.exception))
        self.assertNotIn("INSTALL_ISSUER_PUBLIC_KEYRING_FOR_TEST.bat", str(caught.exception))

    def test_development_installer_validates_and_installs_public_only_ring(self):
        ring, key_id = _ring_with_key()
        with tempfile.TemporaryDirectory() as td:
            source = os.path.join(td, "ALMAS_PUBLIC_KEYRING.json")
            with open(source, "w", encoding="utf-8") as stream:
                json.dump(ring, stream)
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": td, "APPDATA": "", "PROGRAMDATA": ""}):
                result = installer.install(source)
                self.assertEqual(result["active_key_id"], key_id)
                installed = load_development_issuer_keys(result["destination"])
                self.assertEqual(installed["active_key_id"], key_id)
                self.assertEqual(len(installed["keys"]), 1)

    def test_installer_refuses_commercial_builds(self):
        ring, _ = _ring_with_key()
        with tempfile.TemporaryDirectory() as td:
            source = os.path.join(td, "ALMAS_PUBLIC_KEYRING.json")
            with open(source, "w", encoding="utf-8") as stream:
                json.dump(ring, stream)
            with mock.patch.object(installer, "BUILD_CHANNEL", "commercial"):
                with self.assertRaisesRegex(RuntimeError, "فقط برای سورس/بستهٔ توسعه‌ای"):
                    installer.install(source)

    def test_installer_refuses_overwrite_without_replace_and_preserves_backup(self):
        ring1, key1 = _ring_with_key()
        with tempfile.TemporaryDirectory() as td:
            source1 = os.path.join(td, "ring1.json")
            with open(source1, "w", encoding="utf-8") as stream:
                json.dump(ring1, stream)
            env = {"XDG_DATA_HOME": os.path.join(td, "xdg"), "APPDATA": "", "PROGRAMDATA": ""}
            with mock.patch.dict(os.environ, env):
                first = installer.install(source1)
                ring2, key2 = _ring_with_key(ring1["keys"])
                # Build a valid active/verify_only ring retaining the old key.
                source2 = os.path.join(td, "ring2.json")
                with open(source2, "w", encoding="utf-8") as stream:
                    json.dump(ring2, stream)
                with self.assertRaises(FileExistsError):
                    installer.install(source2)
                second = installer.install(source2, replace=True)
                self.assertEqual(second["active_key_id"], key2)
                self.assertTrue(second["backup"] and os.path.isfile(second["backup"]))
                installed = load_development_issuer_keys(second["destination"])
                self.assertEqual({k["key_id"] for k in installed["keys"]}, {key1, key2})

    def test_installer_refuses_ring_that_drops_existing_trusted_key(self):
        ring1, _ = _ring_with_key()
        with tempfile.TemporaryDirectory() as td:
            source1 = os.path.join(td, "ring1.json")
            with open(source1, "w", encoding="utf-8") as stream:
                json.dump(ring1, stream)
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": os.path.join(td, "xdg"), "APPDATA": "", "PROGRAMDATA": ""}):
                installer.install(source1)
                ring2, _ = _ring_with_key()
                source2 = os.path.join(td, "ring2.json")
                with open(source2, "w", encoding="utf-8") as stream:
                    json.dump(ring2, stream)
                with self.assertRaisesRegex(ValueError, "کلیدهای قبلی"):
                    installer.install(source2, replace=True)


if __name__ == "__main__":
    unittest.main()
