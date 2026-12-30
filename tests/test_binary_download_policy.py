"""Guards for setup binary download provenance and pinning policy."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = PROJECT_ROOT / "scripts" / "setup" / "binary-manifest.env"
LINUX_SCRIPT = PROJECT_ROOT / "scripts" / "setup" / "download-binaries.sh"
WINDOWS_SCRIPT = PROJECT_ROOT / "scripts" / "setup" / "download-binaries.bat"
WINDOWS_POWERSHELL_SCRIPT = (
    PROJECT_ROOT / "scripts" / "setup" / "download-binaries.ps1"
)
POLICY_DOC = PROJECT_ROOT / "docs" / "setup" / "binary-download-policy.md"
CORE_REQUIREMENTS = PROJECT_ROOT / "requirements-core.txt"
INITIALIZER = PROJECT_ROOT / "scripts" / "init.sh"


def _read_manifest() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key] = value
    return values


def test_binary_manifest_pins_versions_assets_and_sha256s():
    values = _read_manifest()

    assert values["PIXEAGLE_BINARY_MAVSDK_VERSION"] == "v4.2.0"
    assert values["PIXEAGLE_BINARY_MAVLINK2REST_VERSION"] == "1.1.1"

    for prefix in ["PIXEAGLE_BINARY_MAVSDK", "PIXEAGLE_BINARY_MAVLINK2REST"]:
        assert values[f"{prefix}_BASE_URL"].startswith("https://github.com/mavlink/")
        assert values[f"{prefix}_RELEASE_URL"].startswith("https://github.com/mavlink/")

    for platform_key in [
        "LINUX_X86_64",
        "LINUX_ARM64",
        "LINUX_ARMV7",
        "LINUX_ARMV6",
        "MACOS_X64",
        "MACOS_ARM64",
    ]:
        assert values[f"PIXEAGLE_BINARY_MAVSDK_ASSET_{platform_key}"]
        assert len(values[f"PIXEAGLE_BINARY_MAVSDK_SHA256_{platform_key}"]) == 64
        assert values[f"PIXEAGLE_BINARY_MAVLINK2REST_ASSET_{platform_key}"]
        assert len(values[f"PIXEAGLE_BINARY_MAVLINK2REST_SHA256_{platform_key}"]) == 64

    assert values["PIXEAGLE_BINARY_MAVSDK_ASSET_WINDOWS_X86_64"].endswith(".exe")
    assert len(values["PIXEAGLE_BINARY_MAVSDK_SHA256_WINDOWS_X86_64"]) == 64
    assert values["PIXEAGLE_BINARY_MAVLINK2REST_ASSET_WINDOWS_X86_64"].endswith(
        ".exe"
    )
    assert (
        len(values["PIXEAGLE_BINARY_MAVLINK2REST_SHA256_WINDOWS_X86_64"]) == 64
    )


def test_python_mavsdk_is_reproducibly_pinned():
    requirements = CORE_REQUIREMENTS.read_text(encoding="utf-8")

    assert "mavsdk-grpc == 4.0.5" in requirements
    assert "grpcio >= 1.75.0" in requirements.splitlines()
    policy = POLICY_DOC.read_text(encoding="utf-8")
    assert "separate, exact dependency" in policy
    assert "client and standalone server upgrades" in policy


def test_initializer_summary_reads_binary_versions_from_manifest():
    initializer = INITIALIZER.read_text(encoding="utf-8")

    assert "binary_manifest_version()" in initializer
    assert "PIXEAGLE_BINARY_MAVSDK_VERSION" in initializer
    assert "PIXEAGLE_BINARY_MAVLINK2REST_VERSION" in initializer
    assert "${expected_version:-manifest pin}; checksum verified" in initializer


@pytest.mark.skipif(os.name == "nt", reason="native POSIX shell contract")
def test_linux_downloader_dry_run_uses_manifest_without_writes():
    result = subprocess.run(
        ["bash", str(LINUX_SCRIPT), "--all", "--dry-run"],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    stdout = result.stdout
    assert "Dry-Run Download Plan" in stdout
    assert "mavsdk_server_musl_x86_64" in stdout
    assert "mavlink2rest-x86_64-unknown-linux-musl" in stdout
    assert "Expected SHA256" in stdout
    assert "no files were downloaded or modified" in stdout
    assert "Download failed" not in stdout


def test_linux_downloader_fails_closed_for_checksum_and_records_provenance():
    script = LINUX_SCRIPT.read_text(encoding="utf-8")

    assert "load_binary_manifest || exit 1" in script
    assert "SHA256 mismatch" in script
    assert "rm -f \"$temp_file\"" in script
    assert "record_provenance" in script
    assert "binary-provenance.jsonl" in script
    assert "PIXEAGLE_ALLOW_UNVERIFIED_BINARY=1" in script
    assert "exit 1" in script


def test_windows_downloader_uses_manifest_without_fallback_tags():
    wrapper = WINDOWS_SCRIPT.read_text(encoding="utf-8")
    script = WINDOWS_POWERSHELL_SCRIPT.read_text(encoding="utf-8")

    assert "download-binaries.ps1" in wrapper
    assert "--all" in wrapper
    assert "--mavsdk" in wrapper
    assert "--mavlink2rest" in wrapper
    assert "--dry-run" in wrapper
    assert "Invoke-WebRequest" not in wrapper
    assert "certutil" not in wrapper
    assert "move /y" not in wrapper.lower()

    assert "binary-manifest.env" in script
    assert "binary-provenance.jsonl" in script
    assert "WINDOWS_X86_64" in script
    assert "[System.Security.Cryptography.SHA256]::Create()" in script
    assert "ConvertTo-Json" in script
    assert "TAG_CANDIDATES" not in script
    assert "ASSET_CANDIDATES" not in script
    assert "PIXEAGLE_ALLOW_UNVERIFIED_BINARY" not in script


def test_windows_downloader_is_exclusive_atomic_and_fails_closed():
    script = WINDOWS_POWERSHELL_SCRIPT.read_text(encoding="utf-8")

    assert "PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS" in script
    assert "[System.IO.FileShare]::None" in script
    assert "[Guid]::NewGuid()" in script
    assert "[System.IO.FileMode]::CreateNew" in script
    assert "[System.IO.File]::Move(" in script
    assert "SHA-256 mismatch" in script
    assert "0x00004550" in script
    assert "0x8664" in script
    assert "0x020B" in script
    assert "It was left untouched" in script
    assert "Move-Item -Force" not in script
    assert "Remove-Item" not in script


def test_binary_download_policy_is_linked_and_documents_limits():
    policy = POLICY_DOC.read_text(encoding="utf-8")
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    docs_index = (PROJECT_ROOT / "docs" / "README.md").read_text(encoding="utf-8")
    install_doc = (PROJECT_ROOT / "docs" / "INSTALLATION.md").read_text(
        encoding="utf-8"
    )
    windows_doc = (PROJECT_ROOT / "docs" / "WINDOWS_SETUP.md").read_text(
        encoding="utf-8"
    )

    for required in [
        "scripts/setup/binary-manifest.env",
        "SHA-256",
        "bin/binary-provenance.jsonl",
        "not prove MAVSDK connectivity",
        "PIXEAGLE_ALLOW_UNVERIFIED_BINARY=1",
        "not acceptable for production",
        "certutil -hashfile",
    ]:
        assert required in policy

    assert "Binary Download Policy" in readme
    assert "Binary Download Policy" in docs_index
    assert "binary-manifest.env" in install_doc
    assert "fallback release tags" in windows_doc


def test_init_scripts_do_not_bypass_binary_manifest_verification():
    linux_init = (PROJECT_ROOT / "scripts" / "init.sh").read_text(encoding="utf-8")
    windows_init = (PROJECT_ROOT / "scripts" / "init.bat").read_text(encoding="utf-8")
    windows_setup = (
        PROJECT_ROOT / "scripts" / "windows" / "setup.py"
    ).read_text(encoding="utf-8")

    assert "verifying manifest checksum" in linux_init
    assert "bash \"$download_script\" --mavsdk" in linux_init
    assert "bash \"$download_script\" --mavlink2rest" in linux_init
    assert '|| [[ -f "$PIXEAGLE_DIR/mavsdk_server_bin" ]]' not in linux_init
    assert '|| [[ -f "$PIXEAGLE_DIR/mavlink2rest" ]]' not in linux_init

    assert "scripts\\windows\\setup.py" in windows_init
    assert "download-binaries.ps1" in windows_setup
    assert '"-All"' in windows_setup


@pytest.mark.skipif(os.name == "nt", reason="native POSIX shell contract")
@pytest.mark.parametrize("component", ["mavsdk", "mavlink2rest"])
@pytest.mark.parametrize("unattended,valid_download", [(True, True), (True, False), (False, True)])
def test_existing_binary_replacement_is_unattended_and_checksum_guarded(
    tmp_path, component, unattended, valid_download
):
    setup = tmp_path / "scripts" / "setup"
    setup.mkdir(parents=True)
    script = setup / LINUX_SCRIPT.name
    shutil.copy2(LINUX_SCRIPT, script)
    shutil.copy2(MANIFEST, setup / MANIFEST.name)
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    payload = tmp_path / "payload"
    payload.write_bytes(b"fixture executable\n" * 70000)
    curl = fake_bin / "curl"
    curl.write_text('#!/bin/bash\nwhile [[ "$1" != "-o" ]]; do shift; done\ncp "$TEST_BINARY_PAYLOAD" "$2"\n')
    curl.chmod(0o755)
    name = "mavsdk_server_bin" if component == "mavsdk" else "mavlink2rest"
    destination = tmp_path / "bin" / name
    destination.parent.mkdir()
    destination.write_bytes(b"previous installation")
    destination.chmod(0o755)
    digest = hashlib.sha256(payload.read_bytes()).hexdigest()
    prefix = "MAVSDK" if component == "mavsdk" else "MAVLINK2REST"
    env = dict(os.environ, PATH=f"{fake_bin}:{os.environ['PATH']}",
               PIXEAGLE_NONINTERACTIVE="1" if unattended else "0",
               TEST_BINARY_PAYLOAD=str(payload))
    env[f"PIXEAGLE_{prefix}_SHA256"] = digest if valid_download else "0" * 64
    result = subprocess.run(["bash", str(script), f"--{component}"], env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    if unattended and valid_download:
        assert result.returncode == 0, result.stdout + result.stderr
        assert destination.read_bytes() == payload.read_bytes()
        evidence = json.loads((destination.parent / "binary-provenance.jsonl").read_text())
        assert evidence["actual_sha256"] == digest
    else:
        assert result.returncode != 0
        assert destination.read_bytes() == b"previous installation"
        assert not (destination.parent / "binary-provenance.jsonl").exists()
