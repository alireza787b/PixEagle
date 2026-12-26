import json

import pytest

from classes import aircraft_role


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


def test_camera_activation_requires_a_verified_mds_companion(assignment, tmp_path, monkeypatch):
    mds = tmp_path / "mds"
    mds.mkdir(mode=0o755)
    identity = mds / "node_identity.json"
    monkeypatch.setattr(aircraft_role, "MDS_IDENTITY_PATH", identity)
    monkeypatch.setattr(aircraft_role, "_pixeagle_running", lambda: False)
    monkeypatch.setattr(aircraft_role, "_install_systemd_guard", lambda: None)

    identity.write_text('{"node_uuid": "not-enrolled", "runtime_mode": "real", "hw_id": 1}')
    identity.chmod(0o644)
    assert aircraft_role.mds_installed() is False
    with pytest.raises(RuntimeError, match="No MDS companion"):
        aircraft_role._activate_camera_only()
    assert not assignment.exists()

    identity.write_text('{"node_uuid": "53f19369-f976-4da9-b50b-871029ca3807", "runtime_mode": "real", "hw_id": 1}')
    assert aircraft_role.mds_installed() is True
    aircraft_role._activate_camera_only()
    assert aircraft_role.camera_only() is True
    identity.unlink()
    assert aircraft_role.camera_only() is True
    aircraft_role._restore_standalone()
    assert aircraft_role.camera_only() is False


def test_role_change_requires_the_current_runtime_to_stop(assignment, monkeypatch):
    monkeypatch.setattr(aircraft_role, "mds_installed", lambda: True)
    monkeypatch.setattr(aircraft_role, "_pixeagle_running", lambda: True)
    with pytest.raises(RuntimeError, match="Stop the current PixEagle service"):
        aircraft_role._activate_camera_only()
    assert not assignment.exists()


def test_coordinator_unit_without_identity_leaves_startup_pending(assignment, tmp_path, monkeypatch):
    monkeypatch.setattr(aircraft_role, "MDS_IDENTITY_PATH", tmp_path / "absent" / "node_identity.json")
    aircraft_role.MDS_COORDINATOR_UNIT.touch()
    assert aircraft_role.runtime_role() == "pending"
