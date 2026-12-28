# -*- coding: utf-8 -*-
"""Release-contract checks for the clean Stage523 source archive."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def test_main_launcher_starts_application_directly_without_repair_tools():
    launcher = (ROOT / "RUN_RASME.bat").read_text(encoding="utf-8-sig")
    assert '"%APP_ROOT%\\run_rasme.py"' in launcher
    assert "launch_transfer_repair_stage518.py" not in launcher
    assert "reconcile_split_device_key_stage519.py" not in launcher
    assert 'INSTALL_AND_RUN_STAGE518.bat' not in launcher
    assert "packaging\\requirements-windows-py38.txt" in launcher


def test_legacy_shortcut_names_forward_to_the_main_launcher_only():
    for name in ("INSTALL_AND_RUN_STAGE518.bat", "INSTALL_AND_RUN_STAGE519.bat"):
        text = (ROOT / name).read_text(encoding="utf-8-sig")
        assert 'call "%~dp0RUN_RASME.bat" %*' in text
        assert "launch_transfer_repair" not in text


def test_safir_public_ca_bundle_is_present_and_contains_no_private_key():
    bundle = ROOT / "src" / "rasme_shared_core" / "safir_ca_bundle.pem"
    data = bundle.read_bytes()
    assert len(data) > 100_000
    assert len(re.findall(rb"-----BEGIN CERTIFICATE-----", data)) >= 100
    assert b"-----BEGIN PRIVATE KEY-----" not in data
    assert b"-----BEGIN RSA PRIVATE KEY-----" not in data
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'rasme_shared_core = ["safir_ca_bundle.pem"]' in pyproject


def test_stage521_transfer_implementation_is_in_the_application_source():
    transfer = (ROOT / "src" / "rasme_shared_core" / "license_transfer.py").read_text(encoding="utf-8")
    request = (ROOT / "src" / "rasme_shared_core" / "activation_request.py").read_text(encoding="utf-8")
    assert "def inspect_transfer_target_request" in transfer
    assert "def create_transfer_package" in transfer
    assert "device_label" in transfer
    assert "device_label" in request
