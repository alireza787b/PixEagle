import hashlib
import json
import lzma
from pathlib import Path

import pytest

from tools import sd_card
from tools.sd_cloner import backends, core, release


def device(**updates):
    result = dict(
        id="disk2",
        name="SD reader",
        size=32 * 1024**3,
        removable=True,
        system=False,
        readonly=False,
        mounts=(),
        identity="disk2|34359738368|serial|SD",
        details="bus=USB media=Removable",
    )
    result.update(updates)
    return core.Device(**result)


@pytest.mark.parametrize("updates", [
    {"system": True},
    {"removable": False},
    {"mounts": ("/media/user/boot",)},
    {"readonly": True},
    {"size": 0},
    {"identity": ""},
    {"id": "disk2; rm -rf /"},
])
def test_unsafe_devices_refused(updates):
    with pytest.raises(ValueError):
        core.safe_device(device(**updates), writing=True)


def test_removable_unmounted_card_is_candidate():
    assert core.safe_device(device(), writing=True).id == "disk2"
    assert core.device_status(device()) == "candidate"


def test_confirmation_must_match_exactly():
    expected = core.confirmation_phrase("restore", device())
    assert expected == "RESTORE disk2"
    core.require_confirmation(expected, "RESTORE disk2")
    with pytest.raises(ValueError, match="Confirmation"):
        core.require_confirmation(expected, "restore disk2")


def test_plain_image_report_and_restore_plan(tmp_path):
    payload = b"PixEagle SD cloner test payload" * 1024
    image = tmp_path / "sample.img"
    image.write_bytes(payload)
    sd_card.checksum(image)
    report = core.image_report(image)
    assert report["restored_size"] == len(payload)
    assert report["restored_sha256"] == hashlib.sha256(payload).hexdigest()

    plan = core.plan_restore(image, device(size=len(payload)))
    assert plan.expected_size == len(payload)
    assert plan.expected_hash == report["restored_sha256"]
    with pytest.raises(ValueError, match="capacity"):
        core.plan_restore(image, device(size=len(payload) - 1))


def test_compressed_image_report_uses_restored_digest(tmp_path):
    payload = b"compressed image payload" * 4096
    image = tmp_path / "sample.img.xz"
    image.write_bytes(lzma.compress(payload))
    sd_card.checksum(image)
    report = core.image_report(image)
    assert report["file_sha256"] != report["restored_sha256"]
    assert report["restored_size"] == len(payload)
    assert report["restored_sha256"] == hashlib.sha256(payload).hexdigest()


def test_restore_recheck_refuses_an_image_changed_after_planning(tmp_path):
    image = tmp_path / "sample.img"
    image.write_bytes(b"original payload" * 1024)
    sd_card.checksum(image)
    report = core.image_report(image)

    changed = b"replacement payload" * 1024
    image.write_bytes(changed)
    (tmp_path / "sample.img.sha256").write_text(
        f"{hashlib.sha256(changed).hexdigest()}  {image.name}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="changed"):
        core.recheck_image(image, report["restored_size"], report["restored_sha256"])


def test_backup_plan_requires_existing_output(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        core.plan_backup(device(), tmp_path / "missing")
    folder = tmp_path / "images"
    folder.mkdir()
    plan = core.plan_backup(device(), folder)
    assert plan.operation == "backup"
    assert plan.destination.parent == folder
    assert not plan.destination.exists()


def test_linux_inventory_marks_internal_and_mounted_devices():
    internal = backends.LinuxBackend._convert({
        "path": "/dev/sda", "type": "disk", "size": 500 * 1024**3,
        "tran": "nvme", "rm": False, "model": "Internal SSD",
        "mountpoints": [None], "children": [],
    })
    assert internal.system
    with pytest.raises(ValueError, match="System or internal"):
        core.safe_device(internal)

    mounted = backends.LinuxBackend._convert({
        "path": "/dev/sdz", "type": "disk", "size": 32 * 1024**3,
        "tran": "usb", "rm": True, "model": "SD",
        "mountpoints": [None],
        "children": [{"type": "part", "path": "/dev/sdz1", "mountpoints": ["/media/user/boot"]}],
    })
    assert mounted.removable
    with pytest.raises(ValueError, match="mounted"):
        core.safe_device(mounted)


def test_macos_inventory_parses_removable_and_system_disks():
    listing = {
        "AllDisksAndPartitions": [
            {"DeviceIdentifier": "disk2", "Partitions": [{"MountPoint": "/Volumes/PI"}]},
            {"DeviceIdentifier": "disk0"},
        ]
    }
    info = {
        "disk2": {
            "WholeDisk": True, "TotalSize": 32 * 1024**3, "Removable": "Removable",
            "Internal": False, "Virtual": False, "DiskUUID": "abc",
            "SerialNumber": "serial", "MediaName": "SD", "DeviceNode": "/dev/disk2",
            "Writable": "Yes",
        },
        "disk0": {
            "WholeDisk": True, "TotalSize": 500 * 1024**3, "Removable": "Fixed",
            "Internal": True, "Virtual": False, "DiskUUID": "system",
            "SerialNumber": "system", "MediaName": "Internal", "DeviceNode": "/dev/disk0",
            "Writable": "Yes",
        },
    }
    parsed = {item.id: item for item in backends.DarwinBackend.parse_listing(listing, info)}
    with pytest.raises(ValueError, match="mounted"):
        core.safe_device(parsed["disk2"])
    assert parsed["disk0"].system


def test_windows_inventory_parses_removable_and_system_disks():
    payload = [
        {
            "id": "PhysicalDrive1", "name": "SD", "size": 32 * 1024**3,
            "system": False, "readonly": False, "bus": "USB",
            "media": "Removable media", "serial": "serial", "mounts": [],
        },
        {
            "id": "PhysicalDrive0", "name": "System SSD", "size": 500 * 1024**3,
            "system": True, "readonly": False, "bus": "NVMe",
            "media": "Fixed media", "serial": "system", "mounts": [],
        },
    ]
    parsed = {item.id: item for item in backends.WindowsBackend.parse_json(payload)}
    assert core.safe_device(parsed["PhysicalDrive1"], writing=True)
    with pytest.raises(ValueError, match="System or internal"):
        core.safe_device(parsed["PhysicalDrive0"], writing=True)


def test_windows_single_disk_json_and_usb_reader_are_parsed():
    payload = {
        "id": "PhysicalDrive1", "name": "USB SD Reader", "size": 32 * 1024**3,
        "system": False, "readonly": False, "bus": "USB",
        "media": "Unspecified", "serial": "serial", "mounts": [],
    }
    parsed = backends.WindowsBackend.parse_json(payload)
    assert len(parsed) == 1
    assert core.safe_device(parsed[0], writing=True)
    assert backends.WindowsBackend.parse_json({"disks": payload})[0].id == "PhysicalDrive1"


def test_generic_storage_separation_refuses_image_on_card():
    backend = backends.WindowsBackend()
    with pytest.raises(ValueError, match="on the selected card"):
        backend.assert_storage_separate(
            "/media/user/card/image.img",
            device(mounts=("/media/user/card",)),
        )


def test_audit_record_is_owner_scoped_and_redacted(tmp_path, monkeypatch):
    target = tmp_path / "audit.log"
    monkeypatch.setattr(core, "AUDIT_PATH", target)
    core.audit("backup", device(), None, "error", "line one\nline two\rline three")
    record = json.loads(target.read_text().strip())
    assert record["device_id"] == "disk2"
    assert record["status"] == "error"
    assert record["detail"] == "line one line two line three"


def test_release_prefix_does_not_exempt_private_images(tmp_path):
    folder = tmp_path / "release"
    folder.mkdir()
    (folder / "pixeagle-sd-cloner-private.img").write_bytes(b"private")
    with pytest.raises(ValueError, match="Private-image"):
        release.audit_tree(folder)


def test_release_hygiene_and_checksums(tmp_path):
    folder = tmp_path / "release"
    folder.mkdir()
    artifact = folder / "pixeagle-sd-cloner-dev-linux-x64.tar.gz"
    artifact.write_bytes(b"standalone app")
    checksum_file = release.write_checksums(folder, "SHA256SUMS-linux-x64.txt")
    expected = hashlib.sha256(b"standalone app").hexdigest()
    assert expected in checksum_file.read_text()
    assert release.audit_tree(folder) >= 2

    (folder / "pixeagle-full.img").write_bytes(b"private")
    with pytest.raises(ValueError, match="Private-image"):
        release.audit_tree(folder)
