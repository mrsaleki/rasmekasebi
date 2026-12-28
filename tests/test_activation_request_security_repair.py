import json
import os
import tempfile
import unittest

from rasme_shared_core.device_binding import build_bound_activation_request
from rasme_shared_core.activation_request import (
    ActivationRequestError, load_activation_request_file, normalize_activation_request,
)
from rasme_shared_core.license_requests import load_activation_request, save_activation_request


class ActivationRequestSecurityRepairTests(unittest.TestCase):
    def test_file_loader_adds_marker_only_after_signature_verification(self):
        with tempfile.TemporaryDirectory() as root:
            data_dir = os.path.join(root, "data")
            request = build_bound_activation_request("rasme_kasebi", "a" * 64, data_dir)
            path = os.path.join(root, "request.almasreq")
            save_activation_request(request, path)
            with open(path, "rb") as stream:
                raw_before = stream.read()
            loaded = load_activation_request_file(path)
            self.assertIs(loaded["request_signature_verified"], True)
            self.assertNotIn("request_signature_verified", json.loads(raw_before.decode("utf-8")))
            with open(path, "rb") as stream:
                self.assertEqual(raw_before, stream.read())
            self.assertEqual(request, load_activation_request(path))

    def test_signature_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            request = build_bound_activation_request("rasme_kasebi", "b" * 64, root)
            request["business_name"] = "tampered"
            with self.assertRaises(ActivationRequestError):
                normalize_activation_request(request)

    def test_caller_cannot_forge_verification_marker(self):
        with tempfile.TemporaryDirectory() as root:
            request = build_bound_activation_request("rasme_kasebi", "c" * 64, root)
            request["request_signature_verified"] = True
            with self.assertRaises(ActivationRequestError):
                normalize_activation_request(request)


if __name__ == "__main__":
    unittest.main()
