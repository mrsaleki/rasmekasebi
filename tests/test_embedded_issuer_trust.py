# -*- coding: utf-8 -*-
"""Build-time tests for automatic, public-only issuer-key pinning."""
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "tools", "embed_issuer_keyring.py")
_spec = importlib.util.spec_from_file_location("embed_issuer_keyring", SCRIPT)
_embed = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_embed)


class EmbeddedIssuerTrustTests(unittest.TestCase):
    def test_build_embeds_only_validated_public_material(self):
        with tempfile.TemporaryDirectory() as temp:
            private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
            public = private.public_key()
            der = public.public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            key_id = hashlib.sha256(der).hexdigest()[:24]
            pem = public.public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            ).decode("ascii")
            ring_path = os.path.join(temp, "public_keyring.json")
            output_path = os.path.join(temp, "issuer_trust.py")
            with open(ring_path, "w", encoding="utf-8") as handle:
                json.dump({
                    "format_version": 1,
                    "algorithm": "RSA-PSS-SHA256",
                    "active_key_id": key_id,
                    "keys": [{
                        "key_id": key_id,
                        "status": "active",
                        "public_key_pem": pem,
                    }],
                }, handle)

            result = _embed.write_module(ring_path, output_path)
            namespace = {}
            with open(output_path, "r", encoding="utf-8") as handle:
                source = handle.read()
            exec(compile(source, output_path, "exec"), namespace)
            self.assertEqual(key_id, result["active_key_id"])
            self.assertEqual(key_id, namespace["LICENSE_PUBLIC_KEYRING"]["keys"][0]["key_id"])
            self.assertIn("modulus_hex", source)
            self.assertNotIn("BEGIN PUBLIC KEY", source)
            self.assertNotIn("BEGIN PRIVATE KEY", source)
            self.assertNotIn("private_key_pem", source)

    def test_release_build_embeds_public_ring_and_normal_launcher_avoids_test_profile_overrides(self):
        build_script = os.path.join(ROOT, "BUILD_WINDOWS_RELEASE.ps1")
        launcher = os.path.join(ROOT, "RUN_RASME.bat")
        with open(build_script, "r", encoding="utf-8") as handle:
            build_text = handle.read()
        with open(launcher, "r", encoding="utf-8") as handle:
            launcher_text = handle.read()
        self.assertIn("embed_issuer_keyring.py", build_text)
        self.assertIn("public_keyring.json", build_text)
        self.assertIn('"%APP_ROOT%\\run_rasme.py"', launcher_text)
        self.assertNotIn("ALMAS_LICENSE_ISSUER_DEVELOPMENT_LINK=1", launcher_text)
        self.assertNotIn("DEV_TEST_DATA_STAGE509", launcher_text)
        self.assertNotIn("launch_transfer_repair_stage518.py", launcher_text)

    def test_invalid_keyring_refuses_to_generate_embedded_trust(self):
        with tempfile.TemporaryDirectory() as temp:
            ring_path = os.path.join(temp, "bad.json")
            output_path = os.path.join(temp, "issuer_trust.py")
            with open(ring_path, "w", encoding="utf-8") as handle:
                json.dump({"format_version": 1, "algorithm": "RSA-PSS-SHA256", "active_key_id": "bad", "keys": []}, handle)
            with self.assertRaises(ValueError):
                _embed.write_module(ring_path, output_path)
            self.assertFalse(os.path.exists(output_path))


if __name__ == "__main__":
    unittest.main()
