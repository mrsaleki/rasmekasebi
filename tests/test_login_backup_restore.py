# -*- coding: utf-8 -*-
"""Safety tests for restoring customer data before login."""
import os
import sqlite3
import tempfile
import unittest
import zipfile

from rasme_shared_core import backup as backup_core
from rasme_shared_core.business_profile_store import BusinessProfileDatabase, BusinessProfileService


class LoginBackupRestoreSafetyTests(unittest.TestCase):
    def _database(self, path, value):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        connection = sqlite3.connect(path)
        try:
            connection.execute("CREATE TABLE IF NOT EXISTS restore_probe (value TEXT NOT NULL)")
            connection.execute("DELETE FROM restore_probe")
            connection.execute("INSERT INTO restore_probe(value) VALUES (?)", (value,))
            connection.commit()
        finally:
            connection.close()

    def _value(self, path):
        connection = sqlite3.connect(path)
        try:
            return connection.execute("SELECT value FROM restore_probe").fetchone()[0]
        finally:
            connection.close()

    def _business_profile(self, path, business_name, national_id):
        database = BusinessProfileDatabase(path)
        try:
            database.initialize()
            service = BusinessProfileService(database, data_directory=os.path.dirname(path))
            service.save_profile({
                "business_name": business_name,
                "taxpayer_type": "حقیقی",
                "legal_name": "آزمایش بازیابی",
                "national_or_company_id": national_id,
                "registration_number": "",
                "economic_code": "12345",
                "business_activity": "فروش",
                "phone_primary": "02112345678",
                "phone_secondary": "",
                "mobile": "09121234567",
                "email": "",
                "website": "",
                "province": "تهران",
                "city": "تهران",
                "postal_code": "",
                "address": "نشانی آزمایشی",
                "notes": "",
            }, actor_user_id="restore-test")
        finally:
            database.close()

    def test_backup_restore_restores_business_data_but_not_license_or_device_secrets(self):
        with tempfile.TemporaryDirectory() as root:
            source = os.path.join(root, "source")
            target = os.path.join(root, "target")
            backup_dir = os.path.join(root, "backups")
            os.makedirs(source)
            os.makedirs(target)
            self._database(os.path.join(source, "parties.sqlite3"), "source-parties-data")
            self._business_profile(os.path.join(source, "business.sqlite3"), "فروشگاه صاحب اصلی", "0123456789")
            self._database(os.path.join(target, "parties.sqlite3"), "target-old-data")
            self._business_profile(os.path.join(target, "business.sqlite3"), "فروشگاه آزمایشی مقصد", "9876543210")

            # These are deliberately outside the backup allowlist.
            with open(os.path.join(source, "product_license.json"), "w", encoding="utf-8") as handle:
                handle.write('{"source_license":"must_not_copy"}')
            with open(os.path.join(source, "almas_device_signing_key.dat"), "wb") as handle:
                handle.write(b"source-device-private-key-placeholder")
            source_lock_dir = os.path.join(source, ".almas-license-state")
            os.makedirs(source_lock_dir)
            with open(os.path.join(source_lock_dir, "transfer.lock"), "wb") as handle:
                handle.write(b"source-machine-transfer-lock")

            # Target machine retains its own independent license/device files.
            with open(os.path.join(target, "product_license.json"), "w", encoding="utf-8") as handle:
                handle.write('{"target_license":"keep"}')
            with open(os.path.join(target, "almas_device_signing_key.dat"), "wb") as handle:
                handle.write(b"target-device-private-key")
            target_lock_dir = os.path.join(target, ".almas-license-state")
            os.makedirs(target_lock_dir)
            with open(os.path.join(target_lock_dir, "transfer.lock"), "wb") as handle:
                handle.write(b"target-machine-lock-must-remain")

            backup_path = backup_core.create_backup(source, backup_dir, app_version="test")
            with zipfile.ZipFile(backup_path) as archive:
                names = set(archive.namelist())
                backup_payload = b"".join(archive.read(name) for name in names if name != "manifest.json")
            self.assertIn("parties.sqlite3", names)
            self.assertIn("business.sqlite3", names)
            self.assertNotIn("product_license.json", names)
            self.assertNotIn("almas_device_signing_key.dat", names)
            self.assertFalse(any("transfer.lock" in name or ".almas-license-state" in name for name in names))
            self.assertNotIn(b"source-machine-transfer-lock", backup_payload)

            prepared = backup_core.prepare_restore(backup_path, target)
            self.assertTrue(prepared["ok"])
            self.assertEqual("target-old-data", self._value(os.path.join(target, "parties.sqlite3")))
            applied = backup_core.apply_pending_restore(target)
            self.assertTrue(applied["restored"])
            self.assertEqual("source-parties-data", self._value(os.path.join(target, "parties.sqlite3")))
            restored_profile_db = BusinessProfileDatabase(os.path.join(target, "business.sqlite3"))
            try:
                restored_profile = BusinessProfileService(
                    restored_profile_db, data_directory=target
                ).get_profile()
                self.assertEqual("فروشگاه صاحب اصلی", restored_profile["business_name"])
                self.assertEqual("0123456789", restored_profile["national_or_company_id"])
            finally:
                restored_profile_db.close()
            with open(os.path.join(target, "product_license.json"), "r", encoding="utf-8") as handle:
                self.assertIn('"target_license":"keep"', handle.read())
            with open(os.path.join(target, "almas_device_signing_key.dat"), "rb") as handle:
                self.assertEqual(b"target-device-private-key", handle.read())
            with open(os.path.join(target_lock_dir, "transfer.lock"), "rb") as handle:
                self.assertEqual(b"target-machine-lock-must-remain", handle.read())
            self.assertTrue(os.path.isfile(os.path.join(source_lock_dir, "transfer.lock")))


if __name__ == "__main__":
    unittest.main()
