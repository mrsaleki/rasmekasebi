# -*- coding: utf-8 -*-
"""Static guards for Windows profile and client-side OTP secret policy."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class Stage503PackagingPolicyTests(unittest.TestCase):
    def test_windows_py38_profile_pins_the_documented_legacy_cryptography_build(self):
        requirements = (ROOT / "packaging" / "requirements-windows-py38.txt").read_text(encoding="utf-8")
        launcher = (ROOT / "RUN_RASME.bat").read_text(encoding="utf-8-sig")
        self.assertIn("cryptography==42.0.7", requirements)
        self.assertIn("packaging\\requirements-windows-py38.txt", launcher)
        self.assertNotIn("cryptography==44.0.3", requirements)

    def test_client_otp_has_no_embedded_safir_key_or_direct_fallback(self):
        gateway = (ROOT / "src" / "rasme_shared_core" / "safir_otp_gateway.py").read_text(encoding="utf-8")
        policy = (ROOT / "src" / "rasme_kasebi_persian" / "build_policy.py").read_text(encoding="utf-8")
        verification = (ROOT / "src" / "rasme_shared_core" / "phone_verification.py").read_text(encoding="utf-8")
        self.assertNotIn("_bundled_safir_key", gateway)
        self.assertIn("self.direct_mode = False", gateway)
        self.assertIn("SAFIR_DIRECT_CLIENT_MODE = False", policy)
        self.assertIn("direct_safir_sender=False", verification)
        self.assertIn("self.direct_safir_sender = bool(direct_safir_sender)", verification)
        self.assertIn("https://quiet-butterfly-d922.almas-service.workers.dev", policy)


if __name__ == "__main__":
    unittest.main()
