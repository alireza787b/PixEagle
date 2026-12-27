import json
import runpy
from uuid import UUID

import pytest

from classes import aircraft_role, runtime_identity


@pytest.fixture
def assignment(tmp_path, monkeypatch):
    directory = tmp_path / "pixeagle"
    directory.mkdir(mode=0o755)
    path = directory / "aircraft-role.json"
    monkeypatch.setattr(aircraft_role, "ASSIGNMENT_PATH", path)
    monkeypatch.setattr(aircraft_role, "INSTALLER_UID", directory.stat().st_uid)
    monkeypatch.setattr(aircraft_role, "MDS_COORDINATOR_UNIT", tmp_path / "coordinator.service")
    return path


def test_standalone_without_setup_assignment(assignment):
    assert aircraft_role.camera_only() is False


def test_camera_assignment_applies_from_each_entrypoint(assignment):
    assignment.write_text(json.dumps({"version": 1, "role": "camera_only"}))
    assert aircraft_role.camera_only() is True


@pytest.mark.parametrize("contents", ["", '{"version": 2, "role": "camera_only"}'])
def test_unreadable_assignment_never_activates_aircraft(assignment, contents):
    assignment.write_text(contents)
    assert aircraft_role.camera_only() is True


def test_replaced_assignment_leaves_aircraft_access_disabled(assignment, tmp_path):
    assignment.symlink_to(tmp_path / "absent")
    assert aircraft_role.camera_only() is True


def test_camera_role_and_mds_enrollment_are_independent(assignment, tmp_path, monkeypatch):
    mds = tmp_path / "mds"
    mds.mkdir(mode=0o755)
    identity = mds / "node_identity.json"
    monkeypatch.setattr(aircraft_role, "MDS_IDENTITY_PATH", identity)
    monkeypatch.setattr(aircraft_role, "_pixeagle_running", lambda: False)
    monkeypatch.setattr(aircraft_role, "_install_systemd_guard", lambda: None)

    assert aircraft_role.runtime_role() == "standalone"
    assert aircraft_role.mds_installed() is False
    aircraft_role._activate_camera_only()
    assert aircraft_role.runtime_role() == "camera_only"
    instance = aircraft_role.camera_instance_id()
    assert instance is not None

    identity.write_text('{"node_uuid": "not-enrolled", "runtime_mode": "real", "hw_id": 1}')
    identity.chmod(0o644)
    assert aircraft_role.mds_installed() is False
    identity.write_text('{"node_uuid": "53f19369-f976-4da9-b50b-871029ca3807", "runtime_mode": "real", "hw_id": 1}')
    assert aircraft_role.mds_installed() is True
    assert aircraft_role.camera_instance_id() == instance
    with pytest.raises(RuntimeError, match="Resolve the local MDS aircraft ownership"):
        aircraft_role._restore_standalone()
    identity.unlink()
    assert aircraft_role.camera_only() is True
    aircraft_role._restore_standalone()
    assert aircraft_role.camera_only() is False


def test_role_change_requires_the_current_runtime_to_stop(assignment, monkeypatch):
    monkeypatch.setattr(aircraft_role, "_pixeagle_running", lambda: True)
    with pytest.raises(RuntimeError, match="Stop the current PixEagle service"):
        aircraft_role._activate_camera_only()
    assert not assignment.exists()


def test_coordinator_unit_without_identity_leaves_startup_pending(assignment, tmp_path, monkeypatch):
    monkeypatch.setattr(aircraft_role, "MDS_IDENTITY_PATH", tmp_path / "absent" / "node_identity.json")
    aircraft_role.MDS_COORDINATOR_UNIT.touch()
    assert aircraft_role.runtime_role() == "pending"


@pytest.fixture
def camera_setup(assignment, monkeypatch, tmp_path):
    monkeypatch.setattr(aircraft_role, "MDS_IDENTITY_PATH", tmp_path / "mds.json")
    monkeypatch.setattr(aircraft_role, "_pixeagle_running", lambda: False)
    monkeypatch.setattr(aircraft_role, "_install_systemd_guard", lambda: None)
    monkeypatch.setenv("PIXEAGLE_INSTANCE_ID", "standalone-instance")
    return assignment.with_name("instance-id.json")


def new_runtime():
    # Re-evaluate the startup constants without replacing the process-wide module.
    return runpy.run_path(runtime_identity.__file__)


def test_camera_identity_survives_restart_and_reenable(assignment, camera_setup):
    assert new_runtime()["INSTANCE_ID"] == "standalone-instance"
    assert not camera_setup.exists()
    aircraft_role._activate_camera_only()
    assert json.loads(assignment.read_text()) == {"version": 1, "role": "camera_only"}
    original = camera_setup.stat()
    assert original.st_mode & 0o777 == 0o644
    assert original.st_uid == aircraft_role.INSTALLER_UID
    first = new_runtime()
    assert UUID(first["INSTANCE_ID"]).version == 4
    assert first["INSTANCE_ID_SOURCE"] == "configured"
    assert first["INSTANCE_ID"] == aircraft_role.camera_instance_id()
    second = new_runtime()
    assert second["RUNTIME_ID"] != first["RUNTIME_ID"]
    assert second["INSTANCE_ID"] == first["INSTANCE_ID"]
    aircraft_role._restore_standalone()
    assert aircraft_role.camera_instance_id() is None
    assert new_runtime()["INSTANCE_ID"] == "standalone-instance"
    aircraft_role._activate_camera_only()
    assert new_runtime()["INSTANCE_ID"] == first["INSTANCE_ID"]
    assert camera_setup.stat().st_ino == original.st_ino


def test_legacy_camera_needs_explicit_setup_for_identity(assignment, camera_setup):
    assignment.write_text('{"version": 1, "role": "camera_only"}')
    assignment.chmod(0o644)
    assert new_runtime()["INSTANCE_ID_SOURCE"] == "local_path"
    assert aircraft_role.camera_instance_id() is None
    assert not camera_setup.exists()
    aircraft_role._activate_camera_only()
    assert aircraft_role.camera_instance_id() is not None
    assignment.write_text('{"version": 2, "role": "camera_only"}')
    assert aircraft_role.camera_only()
    assert aircraft_role.camera_instance_id() is None


def test_distinct_camera_installations_receive_distinct_ids(camera_setup, monkeypatch, tmp_path):
    aircraft_role._activate_camera_only()
    first = aircraft_role.camera_instance_id()
    monkeypatch.setattr(aircraft_role, "ASSIGNMENT_PATH", tmp_path / "other" / "aircraft-role.json")
    aircraft_role._activate_camera_only()
    second = aircraft_role.camera_instance_id()
    assert first and second and first != second


@pytest.mark.parametrize("damage", ["malformed", "deep", "nil", "writable", "owner", "symlink"])
def test_invalid_identity_is_never_replaced_or_advertised(camera_setup, damage, monkeypatch):
    aircraft_role._activate_camera_only()
    if damage == "malformed":
        camera_setup.write_text("{")
    elif damage == "deep":
        camera_setup.write_text("[" * 2000 + "]" * 2000)
    elif damage == "nil":
        camera_setup.write_text('{"version":1,"instance_id":"00000000-0000-0000-0000-000000000000"}')
    elif damage == "writable":
        camera_setup.chmod(0o666)
    elif damage == "owner":
        stat = aircraft_role.os.fstat
        inode = camera_setup.stat().st_ino

        def wrong_owner(fd):
            info = stat(fd)
            if info.st_ino == inode:
                return type(info)((*info[:4], info.st_uid + 1, *info[5:]))
            return info

        monkeypatch.setattr(aircraft_role.os, "fstat", wrong_owner)
    else:
        camera_setup.symlink_to(camera_setup.rename(camera_setup.with_suffix(".old")))
    original = camera_setup.read_bytes()
    assert aircraft_role.camera_instance_id() is None
    assert new_runtime()["INSTANCE_ID_SOURCE"] == "local_path"
    with pytest.raises(ValueError, match="Check the existing PixEagle identity"):
        aircraft_role._activate_camera_only()
    assert camera_setup.read_bytes() == original
    assert aircraft_role.camera_only()
