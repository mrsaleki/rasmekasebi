# -*- coding: utf-8 -*-
import json
import os
import tempfile
import unittest

from rasme_shared_core.device_binding import build_bound_activation_request
from rasme_shared_core.license_requests import (
    ActivationRequestError, save_activation_request, load_activation_request,
)
from rasme_shared_core.activation_request import load_activation_request_file, BOUND_REQUEST_FORMAT


class ActivationRequestV2SaveTests(unittest.TestCase):
    def test_signed_generation_two_request_can_be_saved_and_validated_by_issuer_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = os.path.join(directory, "data")
            os.makedirs(data_dir)
            request = build_bound_activation_request(
                "rasme_kasebi", "a" * 64, data_dir,
                business_name="آزمایشگاه نمونه", organization_id="ORG-TEST-1", app_version="0.17.322",
            )
            self.assertEqual(BOUND_REQUEST_FORMAT, request["format"])
            target = os.path.join(directory, "new-device.almasreq")
            saved = save_activation_request(request, target)
            self.assertTrue(os.path.isfile(saved))
            with open(saved, "r", encoding="utf-8") as stream:
                saved_request = json.load(stream)
            self.assertEqual(BOUND_REQUEST_FORMAT, saved_request["format"])
            self.assertTrue(saved_request.get("request_signature"))
            loaded = load_activation_request_file(saved)
            self.assertTrue(loaded.get("request_signature_verified"))
            self.assertEqual("ORG-TEST-1", loaded["organization_id"])
            self.assertEqual(saved_request, load_activation_request(saved))

    def test_malformed_generation_two_request_is_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            target = os.path.join(directory, "bad.almasreq")
            request = {
                "format": BOUND_REQUEST_FORMAT,
                "request_id": "request-1", "product_id": "rasme_kasebi", "device_id": "a" * 64,
                "hardware_fingerprint": "a" * 64, "device_binding_version": 1,
                "device_key_id": "b" * 64, "device_public_key_pem": "not a public key",
                "request_signature": "not-a-signature", "business_name": "آزمایشگاه نمونه",
                "organization_id": "ORG-TEST-1", "app_version": "0.17.322",
                "requested_at": "2026-12-25T00:00:00Z",
            }
            with self.assertRaises(ActivationRequestError):
                save_activation_request(request, target)
            self.assertFalse(os.path.exists(target))

    def test_legacy_generation_one_request_remains_supported(self):
        with tempfile.TemporaryDirectory() as directory:
            request = {
                "format": "ALMAS-ACTIVATION-REQUEST-1",
                "request_id": "legacy-1", "product_id": "rasme_kasebi", "device_id": "c" * 64,
                "business_name": "آزمایشگاه قدیمی", "organization_id": "ORG-LEGACY",
                "app_version": "0.17.1", "requested_at": "2026-12-25T00:00:00Z",
            }
            path = os.path.join(directory, "legacy.almasreq")
            save_activation_request(request, path)
            self.assertEqual(request, load_activation_request(path))


if __name__ == "__main__":
    unittest.main()
