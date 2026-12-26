"""Read the Linux setup assignment that restricts aircraft access."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
import json
import logging
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
from uuid import UUID, uuid4


ASSIGNMENT_PATH = Path("/etc/pixeagle/aircraft-role.json")
INSTANCE_FILE = "instance-id.json"
CAMERA_ASSIGNMENT = {"version": 1, "role": "camera_only"}
INSTALLER_UID = 0
MAX_ASSIGNMENT_BYTES = 4096
MDS_IDENTITY_PATH = Path("/etc/mds/node_identity.json")
MDS_COORDINATOR_UNIT = Path("/etc/systemd/system/coordinator.service")
SYSTEMD_GUARD = Path("/etc/systemd/system/pixeagle.service.d/90-camera-only.conf")
SETUP_LOCK = "\0mds-pixeagle-companion-setup-v1"


def _read_installer_record(directory, name):
    parent = os.fstat(directory)
    if parent.st_uid != INSTALLER_UID or parent.st_mode & 0o022:
        raise PermissionError("Untrusted setup directory")
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as record:
        info = os.fstat(record.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != INSTALLER_UID or info.st_mode & 0o022:
            raise PermissionError("Untrusted setup file")
        encoded = record.read(MAX_ASSIGNMENT_BYTES + 1)
        if len(encoded) > MAX_ASSIGNMENT_BYTES:
            raise ValueError("Setup file is too large")
        return json.loads(encoded)


def _require_camera_assignment(directory):
    data = _read_installer_record(directory, ASSIGNMENT_PATH.name)
    if data != CAMERA_ASSIGNMENT or type(data["version"]) is not int:
        raise ValueError("Unsupported aircraft assignment")


def _read_instance_id(directory) -> str:
    try:
        record = _read_installer_record(directory, INSTANCE_FILE)
    except RecursionError as exc:
        raise ValueError("Invalid PixEagle instance record") from exc
    value = record.get("instance_id") if isinstance(record, dict) else None
    if (not isinstance(value, str) or type(record.get("version")) is not int
            or record != {"version": 1, "instance_id": value}):
        raise ValueError("Unsupported PixEagle instance record")
    parsed = UUID(value)
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("Invalid PixEagle instance ID")
    return value


def camera_instance_id() -> str | None:
    """Only a verified assignment and ID together identify a camera installation."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        directory = os.open(ASSIGNMENT_PATH.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            _require_camera_assignment(directory)
            return _read_instance_id(directory)
        finally:
            os.close(directory)
    except (OSError, ValueError):
        return None


def camera_only() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    try:
        directory = os.open(ASSIGNMENT_PATH.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return False
    except OSError:
        logging.warning("PixEagle setup assignment is unavailable. Aircraft access is disabled.")
        return True
    try:
        _require_camera_assignment(directory)
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        logging.warning("PixEagle setup assignment needs review. Aircraft access is disabled.")
    finally:
        os.close(directory)
    return True


def _mds_installation() -> dict | None:
    if not sys.platform.startswith("linux"):
        return None
    try:
        directory = os.open(MDS_IDENTITY_PATH.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            data = _read_installer_record(directory, MDS_IDENTITY_PATH.name)
        finally:
            os.close(directory)
        if (UUID(data["node_uuid"]).int > 0 and data["runtime_mode"] in {"real", "sitl"}
                and type(data["hw_id"]) is int and data["hw_id"] > 0):
            return data
    except FileNotFoundError:
        return None
    except (OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValueError("The local MDS installation needs review") from exc
    raise ValueError("The local MDS installation needs review")


def mds_installed() -> bool:
    try:
        return _mds_installation() is not None
    except ValueError:
        return False


def runtime_role() -> str:
    if camera_only():
        return "camera_only"
    try:
        peer = _mds_installation()
    except ValueError:
        return "pending"
    if peer is not None or MDS_COORDINATOR_UNIT.exists() or MDS_COORDINATOR_UNIT.is_symlink():
        return "pending"
    return "standalone"


def _pixeagle_running() -> bool:
    for process in Path("/proc").iterdir():
        if not process.name.isdecimal():
            continue
        try:
            values = (process / "environ").read_bytes().split(b"\0")
            command = (process / "cmdline").read_bytes().split(b"\0")
            cwd = (process / "cwd").resolve(strict=True)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if any(value.startswith(b"PIXEAGLE_RUN_ID=") for value in values):
            if any(value.startswith(b"PIXEAGLE_PROJECT_ROOT=") for value in values):
                return True
        for arg in command[:3]:
            target = cwd / os.fsdecode(arg)
            if target.name == "main.py" and target.parent.name == "src":
                if (target.parent / "classes/runtime_identity.py").is_file():
                    return True
            if target.name in {"mavlink2rest", "mavlink2rest.sh", "mavsdk_server_bin"}:
                for root in (target.parent, *target.parents[1:3]):
                    if (root / "src/classes/runtime_identity.py").is_file():
                        return True
    return False


def _install_systemd_guard() -> None:
    guard = (
        "[Service]\n"
        "ExecStartPre=/bin/sh -c 'test ! -e /etc/pixeagle/aircraft-role.json && "
        "test ! -L /etc/pixeagle/aircraft-role.json || test -r src/classes/aircraft_role.py'\n"
    )
    SYSTEMD_GUARD.parent.mkdir(mode=0o755, exist_ok=True)
    parent = SYSTEMD_GUARD.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != INSTALLER_UID or parent.st_mode & 0o022:
        raise PermissionError("The PixEagle service override directory needs review")
    try:
        with SYSTEMD_GUARD.open("x", encoding="utf-8") as installed:
            installed.write(guard)
            os.fchmod(installed.fileno(), 0o644)
    except FileExistsError:
        if SYSTEMD_GUARD.is_symlink() or SYSTEMD_GUARD.read_text(encoding="utf-8") != guard:
            raise RuntimeError("Resolve the existing PixEagle service startup guard before setup")
    if Path("/run/systemd/system").is_dir():
        subprocess.run(["systemctl", "daemon-reload"], check=True, timeout=10)


def _write_setup_record(path, data, *, replace):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as pending:
        temporary = Path(pending.name)
        try:
            json.dump(data, pending)
            pending.flush()
            os.fchmod(pending.fileno(), 0o644)
            os.fsync(pending.fileno())
            if replace:
                os.replace(temporary, path)
            else:
                os.link(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def _activate_camera_only() -> None:
    if os.geteuid() != INSTALLER_UID:
        raise PermissionError("Use the PixEagle setup command with sudo")
    with _setup_lock():
        if not mds_installed():
            raise RuntimeError("No MDS companion setup was detected")
        if _pixeagle_running():
            raise RuntimeError("Stop the current PixEagle service before enabling camera-only mode")
        _install_systemd_guard()
        directory = ASSIGNMENT_PATH.parent
        directory.mkdir(mode=0o755, exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != INSTALLER_UID or info.st_mode & 0o022:
            raise PermissionError("The PixEagle setup directory needs review")
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                _read_instance_id(fd)
            except FileNotFoundError:
                instance = {"version": 1, "instance_id": str(uuid4())}
                _write_setup_record(directory / INSTANCE_FILE, instance, replace=False)
            except (OSError, ValueError) as exc:
                raise ValueError(f"Check the existing PixEagle identity at {directory / INSTANCE_FILE}") from exc
            _write_setup_record(ASSIGNMENT_PATH, CAMERA_ASSIGNMENT, replace=True)
            os.fsync(fd)
        finally:
            os.close(fd)


def _restore_standalone() -> None:
    if os.geteuid() != INSTALLER_UID:
        raise PermissionError("Use the PixEagle setup command with sudo")
    with _setup_lock():
        if MDS_IDENTITY_PATH.exists() or MDS_IDENTITY_PATH.is_symlink():
            raise RuntimeError("Resolve the local MDS aircraft ownership before restoring standalone access")
        if MDS_COORDINATOR_UNIT.exists() or MDS_COORDINATOR_UNIT.is_symlink():
            raise RuntimeError("Resolve the installed MDS coordinator before restoring standalone access")
        if _pixeagle_running():
            raise RuntimeError("Stop the current PixEagle service before restoring standalone access")
        try:
            directory = os.open(ASSIGNMENT_PATH.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return
        try:
            parent = os.fstat(directory)
            if parent.st_uid != INSTALLER_UID or parent.st_mode & 0o022:
                raise PermissionError("The PixEagle setup directory needs review")
            try:
                _require_camera_assignment(directory)
            except FileNotFoundError:
                return
            os.unlink(ASSIGNMENT_PATH.name, dir_fd=directory)
            os.fsync(directory)
        finally:
            os.close(directory)


@contextmanager
def _setup_lock():
    with socket.socket(socket.AF_UNIX) as lock:
        lock.bind(SETUP_LOCK)
        yield


def aircraft_start_transaction():
    if not sys.platform.startswith("linux") or (os.environ.get("PIXEAGLE_PROJECT_ROOT") and os.environ.get("PIXEAGLE_RUN_ID")):
        return nullcontext()
    return _setup_lock()


def _locked_start(argv: list[str]) -> int:
    with aircraft_start_transaction():
        return subprocess.call(argv)


def _exec_aircraft_service(argv: list[str]) -> None:
    with aircraft_start_transaction():
        if runtime_role() != "standalone":
            raise RuntimeError("MAVLink2REST startup is unavailable under the current companion setup")
        os.execv(argv[0], argv)


if __name__ == "__main__":
    args = sys.argv[1:]
    try:
        if args == ["--mds-present"]:
            raise SystemExit(0 if mds_installed() else 1)
        if args == ["--runtime-role"]:
            print(runtime_role())
        elif args == ["--activate-camera-only"]:
            _activate_camera_only()
            print("PixEagle is set up for camera-only operation")
        elif args == ["--restore-standalone"]:
            _restore_standalone()
            print("PixEagle standalone startup was restored")
        elif len(args) > 1 and args[0] == "--locked-start":
            raise SystemExit(_locked_start(args[1:]))
        elif len(args) > 1 and args[0] == "--exec-aircraft-service":
            _exec_aircraft_service(args[1:])
        elif not args:
            print("camera_only" if camera_only() else "standalone")
        else:
            raise ValueError("Unrecognized PixEagle setup action")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"PixEagle setup: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
