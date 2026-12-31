"""Test the simulation launcher without binding real ports or starting PX4."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux lab launcher")
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/sitl/xplane_telemetry.sh"


@pytest.fixture
def lab(tmp_path):
    root = tmp_path / "lab with spaces"
    tools = root / "bin"
    tools.mkdir(parents=True)
    (root / "scripts/setup").mkdir(parents=True)
    script = root / "scripts/sitl" / SCRIPT.name
    script.parent.mkdir()
    shutil.copyfile(SCRIPT, script)
    # Force the fixture architecture, no serial hardware and a private listener list.
    for name, body in {
        "uname": 'if [ "$1" = -m ]; then echo x86_64; else echo Linux; fi',
        "ss": 'echo "$LISTENERS"',
        "mavlink2rest": "touch unexpected; exit 1",
        "mavlink-routerd": "touch unexpected; exit 1",
    }.items():
        tool = tools / name
        tool.write_text("#!/bin/sh\n" + body + "\n")
        tool.chmod(0o700)
    digest = hashlib.sha256((tools / "mavlink2rest").read_bytes()).hexdigest()
    (root / "scripts/setup/binary-manifest.env").write_text(
        f"PIXEAGLE_BINARY_MAVLINK2REST_SHA256_LINUX_X86_64={digest}\n"
    )
    if any(Path("/dev").glob("ttyACM*")) or any(Path("/dev").glob("ttyUSB*")):
        pytest.skip("lab launcher rejects actual serial nodes")

    def run(*args, listeners=""):
        return subprocess.run(
            ["bash", str(script), *args],
            env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}", "LISTENERS": listeners},
            timeout=10,
            capture_output=True,
            text=True,
        )

    yield root, run
    assert not (root / "unexpected").exists()


def test_explicit_opt_in_and_dry_check(lab):
    root, run = lab
    assert run().returncode == 2
    assert run("--check", "--simulation-only").returncode == 2
    assert run("--check").returncode == 0
    (root / "bin/mavlink2rest").write_text("unexpected binary")
    assert "unverified MAVLink2REST" in run("--simulation-only").stderr


@pytest.mark.parametrize("port", [12550, 14540, 14550, 14569, 15760, 8088, 50051])
def test_conflicting_service_is_left_alone(lab, port):
    _, run = lab
    result = run("--simulation-only", listeners=f"tcp LISTEN 0 128 0.0.0.0:{port} 0.0.0.0:*")
    assert result.returncode == 1
    assert "Port in use" in result.stderr
