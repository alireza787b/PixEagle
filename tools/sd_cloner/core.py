from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import re
import sys
import time

from tools import sd_card

CHUNK = 4 * 1024 * 1024
AUDIT_PATH = Path.home() / ".pixeagle-sd-cloner" / "audit.log"
OPERATIONS = ("backup", "restore")


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    size: int
    removable: bool
    system: bool
    readonly: bool
    mounts: tuple[str, ...]
    identity: str
    details: str = ""

    @property
    def display_size(self) -> str:
        return format_size(self.size)


@dataclass(frozen=True)
class Plan:
    operation: str
    device: Device
    image: Path | None
    destination: Path | None
    confirmation: str
    steps: tuple[str, ...]
    expected_size: int | None = None
    expected_hash: str | None = None


def format_size(value: int) -> str:
    amount = float(max(0, value))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if amount < 1024 or unit == "TiB":
            return f"{amount:.1f} {unit}" if unit != "B" else f"{int(amount)} B"
        amount /= 1024
    return f"{amount:.1f} TiB"


def safe_device(device: Device, writing: bool = False) -> Device:
    if not re.fullmatch(r"[A-Za-z0-9_./:\\-]+", device.id):
        raise ValueError("Device identifier is not safe for a destructive operation.")
    if not device.identity:
        raise ValueError("Device has no stable identity.")
    if device.size <= 0:
        raise ValueError("Device has no usable capacity.")
    if device.system:
        raise ValueError("System or internal disk refused.")
    if not device.removable:
        raise ValueError("Only removable SD/USB media are supported.")
    if device.mounts:
        raise ValueError("Card partitions are mounted. Eject or unmount the card, then refresh.")
    if writing and device.readonly:
        raise ValueError("The destination is write-protected.")
    return device


def device_status(device: Device, writing: bool = False) -> str:
    try:
        safe_device(device, writing=writing)
    except ValueError as exc:
        return f"protected: {exc}"
    return "candidate"


def confirmation_phrase(operation: str, device: Device) -> str:
    if operation not in OPERATIONS:
        raise ValueError(f"Unsupported operation: {operation}")
    safe_device(device, writing=operation == "restore")
    return f"{operation.upper()} {device.id}"


def require_confirmation(expected: str, actual: str) -> None:
    if actual.strip() != expected:
        raise ValueError(f"Confirmation did not match. Type {expected} exactly.")


def image_report(image: str | Path) -> dict[str, object]:
    path = Path(image).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"Image not found: {path}")
    file_hash = sd_card.verify(path)
    restored_size, restored_hash = sd_card.image_details(path)
    return {
        "path": str(path),
        "file_sha256": file_hash,
        "restored_size": restored_size,
        "restored_sha256": restored_hash,
    }


def recheck_image(
    image: str | Path,
    expected_size: int | None,
    expected_hash: str | None,
) -> dict[str, object]:
    if expected_size is None or expected_hash is None:
        raise ValueError("Restore plan is missing verified image details.")
    report = image_report(image)
    if int(report["restored_size"]) != int(expected_size) or str(report["restored_sha256"]) != str(expected_hash):
        raise ValueError("Image changed since it was verified. Review and plan again.")
    return report


def plan_backup(device: Device, output: str | Path) -> Plan:
    safe_device(device)
    folder = Path(output).expanduser().resolve()
    if not folder.is_dir():
        raise ValueError(f"Output folder does not exist: {folder}")
    target = folder / time.strftime("pixeagle-sd-%Y%m%d-%H%M%S")
    if target.exists():
        raise ValueError(f"Backup folder already exists: {target}")
    return Plan(
        operation="backup",
        device=device,
        image=None,
        destination=target,
        confirmation=confirmation_phrase("backup", device),
        steps=(
            "Read the whole removable card",
            "Write a SHA-256 sidecar and private manifest",
            "Never modify the source card",
        ),
    )


def plan_restore(image: str | Path, device: Device) -> Plan:
    report = image_report(image)
    safe_device(device, writing=True)
    size = int(report["restored_size"])
    if size > device.size:
        raise ValueError(
            f"Image restores {format_size(size)} and exceeds the card capacity "
            f"of {device.display_size}."
        )
    return Plan(
        operation="restore",
        device=device,
        image=Path(str(report["path"])),
        destination=None,
        confirmation=confirmation_phrase("restore", device),
        steps=(
            "Verify image checksum and decompression",
            "Recheck destination identity",
            "Write the image to the whole card",
            "Read back and compare SHA-256",
        ),
        expected_size=size,
        expected_hash=str(report["restored_sha256"]),
    )


def _username() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return os.environ.get("USER") or os.environ.get("USERNAME") or "unknown"


def audit(operation: str, device: Device | None, image: str | Path | None, status: str, detail: str = "") -> None:
    detail_text = str(detail).replace("\r", " ").replace("\n", " ")[:600]
    record = {
        "at": datetime.now(timezone.utc).isoformat(),
        "operation": operation,
        "device_id": device.id if device else None,
        "device_identity": device.identity if device else None,
        "image": str(image) if image else None,
        "status": status,
        "detail": detail_text,
        "user": _username(),
        "platform": sys.platform,
    }
    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with AUDIT_PATH.open("a", encoding="utf-8") as output:
        output.write(json.dumps(record, sort_keys=True) + "\n")
    try:
        os.chmod(AUDIT_PATH.parent, 0o700)
        os.chmod(AUDIT_PATH, 0o600)
    except OSError:
        pass


def read_audit(limit: int = 80) -> list[str]:
    if not AUDIT_PATH.is_file():
        return []
    lines = AUDIT_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
    return lines[-limit:]


def write_manifest(
    folder: Path,
    device: Device,
    backend: str,
    image_name: str,
    image_hash: str,
    restored_size: int,
) -> None:
    manifest = {
        "created": datetime.now(timezone.utc).isoformat(),
        "backend": backend,
        "source_device": {
            "id": device.id,
            "name": device.name,
            "size": device.size,
            "identity": device.identity,
            "details": device.details,
        },
        "image": image_name,
        "image_sha256": image_hash,
        "restored_size": restored_size,
        "note": "Private installation snapshot, not a factory image or public release artifact.",
    }
    (folder / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
