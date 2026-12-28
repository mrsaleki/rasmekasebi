# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from almas_service import almas_connect_credentials as vault
from almas_service.bale_bot_validation import validate_bale_bot_token, BaleBotValidationError


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return json.dumps(self.body).encode("utf-8")


class AlmasConnectCredentialTests(unittest.TestCase):
    def test_normalize_token_and_api_url(self):
        raw = "  https://tapi.bale.ai/bot123456:AbCd_Ef-987/getMe  "
        self.assertEqual(vault.normalize_bale_bot_token(raw), "123456:AbCd_Ef-987")

    def test_rejects_non_bale_or_malformed_token(self):
        for raw in ("", "@almas_servicebot", "https://evil.example/bot123:abc", "123 abc"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    vault.normalize_bale_bot_token(raw)

    def test_token_is_encrypted_before_disk_write_and_round_trips(self):
        token = "123456:Secret_Bot_Token-xyz"
        prefix = b"TEST-ENCRYPTED:"

        def fake_dpapi(data, protect):
            if protect:
                return prefix + data
            if not data.startswith(prefix):
                raise vault.CredentialStoreError("decrypt failed")
            return data[len(prefix):]

        with tempfile.TemporaryDirectory() as temp_dir:
            store = vault.AlmasConnectCredentialStore(temp_dir)
            with mock.patch.object(vault, "_dpapi_transform", side_effect=fake_dpapi):
                hint = store.save_bale_bot_token(token, "almas_servicebot")
                raw_file = store.path.read_text(encoding="utf-8")
                self.assertNotIn(token, raw_file)
                self.assertIn("bot_token_dpapi", raw_file)
                self.assertEqual(hint, "••••" + token[-4:])
                self.assertEqual(store.load_bale_bot_token(), token)
                self.assertEqual(store.token_hint(), hint)
                self.assertTrue(store.is_configured())

    def test_clear_removes_ciphertext(self):
        token = "123456:Secret_Bot_Token-xyz"
        prefix = b"TEST-ENCRYPTED:"

        def fake_dpapi(data, protect):
            return prefix + data if protect else data[len(prefix):]

        with tempfile.TemporaryDirectory() as temp_dir:
            store = vault.AlmasConnectCredentialStore(temp_dir)
            with mock.patch.object(vault, "_dpapi_transform", side_effect=fake_dpapi):
                store.save_bale_bot_token(token, "almas_servicebot")
                store.clear_bale_bot_token()
                if store.path.exists():
                    raw_file = store.path.read_text(encoding="utf-8")
                    self.assertNotIn(token, raw_file)
                    self.assertNotIn("bot_token_dpapi", raw_file)
                self.assertFalse(store.is_configured())

    def test_dpapi_fails_closed_outside_windows(self):
        with mock.patch.object(vault.os, "name", "posix"):
            with self.assertRaises(vault.CredentialStoreError):
                vault._dpapi_transform(b"test", protect=True)

    def test_validation_returns_only_public_bot_metadata(self):
        token = "123456:Secret_Bot_Token-xyz"
        captured = {}

        def fake_open(request, timeout=10, context=None):
            captured["url"] = request.full_url
            captured["timeout"] = timeout
            return FakeResponse({
                "ok": True,
                "result": {"id": 123456, "username": "almas_servicebot", "first_name": "Almas Service"},
            })

        result = validate_bale_bot_token(token, opener=fake_open)
        self.assertEqual(result["bot_username"], "almas_servicebot")
        self.assertEqual(result["bot_name"], "Almas Service")
        self.assertNotIn("token", result)
        self.assertIn(token, captured["url"])

    def test_validation_error_never_echoes_token(self):
        token = "123456:Secret_Bot_Token-xyz"

        def fake_open(request, timeout=10, context=None):
            raise OSError("network failed for " + request.full_url)

        with self.assertRaises(BaleBotValidationError) as caught:
            validate_bale_bot_token(token, opener=fake_open)
        self.assertNotIn(token, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
