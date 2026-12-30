"""Native Windows checks for setup/launcher contracts."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(os.name != "nt", reason="native Windows contract"),
]
REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh.exe"])
def test_powershell_bootstrap_clones_and_fast_forwards_with_spaces(tmp_path, shell):
    """Run the real source/update path offline in Windows PowerShell and Core."""
    if not shutil.which(shell):
        pytest.skip(f"{shell} is not available")
    origin = tmp_path / "local origin"
    target = tmp_path / "Core preview"
    origin.mkdir()

    def git(*args):
        subprocess.run(["git", *args], cwd=origin, check=True, timeout=30)

    git("init", "-b", "main")
    git("config", "user.name", "Bootstrap test")
    git("config", "user.email", "test@example.invalid")
    git("config", "commit.gpgsign", "false")
    (origin / "scripts").mkdir()
    (origin / "configs").mkdir()
    defaults = Path("configs/config_default.yaml")
    (origin / defaults).write_text("Preview: 1\n", encoding="ascii")
    # Isolate installer behavior from the separate full dependency/build job.
    (origin / "scripts/init.bat").write_text(
        '@if not "%1"=="--non-interactive" exit /b 2\n'
        '@if not "%2"=="--without-sidecars" exit /b 3\n'
        r"@if exist configs\.config_default_preupdate.yaml "
        r"move /y configs\.config_default_preupdate.yaml ..\saved.yaml" "\n"
        "@exit /b 0\n",
        encoding="ascii",
    )
    git("add", ".")
    git("commit", "-m", "Original")

    # Simulate a launcher that reports an unavailable version on stderr.
    # The supported python.exe on PATH must still be probed.
    shutil.copyfile(shutil.which("where.exe"), tmp_path / "py.exe")
    env = {
        **os.environ,
        "PATH": os.pathsep.join(
            [str(tmp_path), str(Path(sys.executable).parent), os.environ["PATH"]]
        ),
        "PIXEAGLE_ENABLE_EXPERIMENTAL_WINDOWS": "1",
        "PIXEAGLE_HOME": str(target),
        "PIXEAGLE_BRANCH": "main",
        "PIXEAGLE_WINDOWS_NONINTERACTIVE": "1",
        "PIXEAGLE_WINDOWS_SKIP_SOURCE_UPDATE": "0",
        "PIXEAGLE_VENV_DIR": sys.prefix,
    }
    # Python may inherit incompatible PowerShell 7 modules from a CI shell.
    # Let Windows PowerShell load its own built-in modules.
    env.pop("PSMODULEPATH", None)
    bootstrap = tmp_path / "bootstrap.ps1"
    source = (REPO_ROOT / "install.ps1").read_text(encoding="utf-8")
    upstream = "https://github.com/alireza787b/PixEagle.git"
    assert upstream in source
    bootstrap.write_text(source.replace(upstream, origin.as_uri()), encoding="utf-8-sig")

    def install():
        return subprocess.run(
            [
                shell, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-Command", "Get-Content .\\bootstrap.ps1 -Raw | Invoke-Expression",
            ],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    result = install()
    assert result.returncode == 0, result.stdout + result.stderr
    assert (target / defaults).read_text() == "Preview: 1\n"
    (origin / defaults).write_text("Preview: 2\n", encoding="ascii")
    git("commit", "-am", "Upgrade")
    result = install()
    assert result.returncode == 0, result.stdout + result.stderr
    assert (target / defaults).read_text() == "Preview: 2\n"
    assert (tmp_path / "saved.yaml").read_text() == "Preview: 1\n"

    (target / defaults).write_text("Preview: custom\n", encoding="ascii")
    result = install()
    assert result.returncode != 0
    assert "local changes" in result.stdout
    assert (target / defaults).read_text() == "Preview: custom\n"


@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh.exe"])
def test_credential_acl_helper_secures_directory_and_file(tmp_path, shell):
    if not shutil.which(shell):
        pytest.skip(f"{shell} is not available")
    protected = tmp_path / "test credentials"
    protected.mkdir()
    account = protected / "account.json"
    helper = REPO_ROOT / "scripts/windows/secure-file.ps1"
    command = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(helper), "-Path"]
    # Elevated runners can create directories owned by Administrators.
    # Establish the expected user owner before narrowing this fixture's ACL.
    subprocess.run(
        [*command, str(protected), "-Directory"], check=True, capture_output=True, timeout=30
    )
    # A default secondary NTFS volume often grants Modify without WRITE_OWNER.
    # Restrict only this disposable fixture, leaving the test runner unchanged.
    identity = subprocess.check_output(["whoami.exe", "/user", "/fo", "csv", "/nh"])
    sid = re.search(rb"S-1-[0-9-]+", identity).group().decode("ascii")
    subprocess.run(
        ["icacls.exe", str(protected), "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)M"],
        check=True,
        capture_output=True,
        timeout=30,
    )
    account.write_text("{}\n", encoding="ascii")
    for args in ([str(protected), "-Directory"], [str(account)]):
        result = subprocess.run(
            [*command, *args],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "ACL is owner-only" in result.stdout
    assert account.read_text() == "{}\n"


def _prepare_launcher_project(root: Path, venv_name: str) -> Path:
    launcher = root / "scripts" / "components" / "main.bat"
    launcher.parent.mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "scripts" / "components" / "main.bat", launcher)
    main_script = root / "src" / "main.py"
    main_script.parent.mkdir()
    main_script.write_text("raise SystemExit(0)\n", encoding="utf-8")
    activate = root / venv_name / "Scripts" / "activate.bat"
    activate.parent.mkdir(parents=True)
    activate.write_text("@exit /b 0\r\n", encoding="ascii")
    shutil.copy2(Path(sys.executable), activate.parent / "python.exe")
    return launcher


@pytest.mark.parametrize("venv_name", [".venv", "venv"])
def test_main_launcher_preflight_resolves_canonical_and_legacy_venvs(tmp_path, venv_name):
    launcher = _prepare_launcher_project(tmp_path, venv_name)

    result = subprocess.run(
        [os.environ["COMSPEC"], "/d", "/c", str(launcher), "--check"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_main_launcher_preflight_honors_relative_override(tmp_path):
    launcher = _prepare_launcher_project(tmp_path, "custom-env")
    env = os.environ.copy()
    env["PIXEAGLE_VENV_DIR"] = "custom-env"

    result = subprocess.run(
        [env["COMSPEC"], "/d", "/c", str(launcher), "--check"],
        cwd=tmp_path,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_main_launcher_rejects_activation_script_without_interpreter(tmp_path):
    launcher = _prepare_launcher_project(tmp_path, ".venv")
    (tmp_path / ".venv" / "Scripts" / "python.exe").unlink()

    result = subprocess.run(
        [os.environ["COMSPEC"], "/d", "/c", str(launcher), "--check"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert "interpreter not found" in (result.stdout + result.stderr)


def test_run_launcher_fails_before_claiming_success_without_backend_venv():
    env = os.environ.copy()
    env["PIXEAGLE_VENV_DIR"] = "definitely-missing-test-venv"

    result = subprocess.run(
        [env["COMSPEC"], "/d", "/c", r"scripts\run.bat", "-m", "-k"],
        cwd=REPO_ROOT,
        env=env,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )

    combined = result.stdout + result.stderr
    assert result.returncode == 1
    assert "virtual-environment interpreter not found" in combined
    assert "All Services Launched" not in combined
