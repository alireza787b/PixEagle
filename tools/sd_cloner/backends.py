from __future__ import annotations

import hashlib
import json
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

from tools import sd_card
from tools.sd_cloner.core import CHUNK, Device, format_size, safe_device, write_manifest

Progress = Callable[[str, int, int], None] | None


def _progress(progress: Progress, message: str, done: int = 0, total: int = 0) -> None:
    if progress:
        progress(message, done, total)


def _hash_stream(source, observed: "hashlib._Hash", limit: int | None = None) -> int:
    count = 0
    while True:
        amount = CHUNK if limit is None else min(CHUNK, limit - count)
        if limit is not None and amount <= 0:
            break
        chunk = source.read(amount)
        if not chunk:
            break
        observed.update(chunk)
        count += len(chunk)
    return count


def _compact(value: object) -> str:
    return str(value).replace("\r", " ").replace("\n", " ")


class Backend:
    name = "unknown"

    def list_devices(self) -> list[Device]:
        raise NotImplementedError

    def recheck(self, device: Device, writing: bool = False) -> Device:
        current = next((item for item in self.list_devices() if item.id == device.id), None)
        if current is None or current.identity != device.identity:
            raise ValueError("Device identity changed. Reconnect and begin again.")
        safe_device(current, writing=writing)
        return current

    def assert_storage_separate(self, path: str | Path, device: Device) -> None:
        resolved = str(Path(path).expanduser().resolve())
        for mount in device.mounts:
            base = str(mount).rstrip("\\/")
            if not base:
                continue
            if resolved == base or resolved.startswith(base + os.sep) or resolved.startswith(base + "\\"):
                raise ValueError("Image/output is on the selected card. Choose another storage device.")

    def backup(self, device: Device, target: Path, progress: Progress = None) -> Path:
        raise NotImplementedError

    def restore(
        self,
        image: Path,
        device: Device,
        report: dict[str, object],
        progress: Progress = None,
    ) -> None:
        raise NotImplementedError


def _finish_backup(
    partial: Path,
    target: Path,
    device: Device,
    backend: str,
    progress: Progress,
) -> Path:
    if partial.stat().st_size != device.size:
        raise ValueError("Read size differs from the card capacity; the partial image was retained.")
    partial.replace(target)
    image_hash = sd_card.checksum(target)
    write_manifest(target.parent, device, backend, target.name, image_hash, target.stat().st_size)
    _progress(progress, "Backup complete", device.size, device.size)
    return target


class LinuxBackend(Backend):
    name = "linux"

    @staticmethod
    def _convert(raw: dict) -> Device:
        mounts = tuple(
            mount
            for node in sd_card.nodes(raw)
            for mount in (node.get("mountpoints") or [])
            if mount
        )
        removable = bool(raw.get("rm") or raw.get("tran") in ("usb", "mmc"))
        protected_mounts = ("/", "/boot", "/boot/efi", "/home", "/usr", "/var")
        system = (not removable) or any(mount in protected_mounts for mount in mounts)
        identity = "|".join(str(raw.get(key, "")) for key in ("path", "size", "serial", "maj:min", "model"))
        details = (
            f"transport={raw.get('tran') or 'unknown'} "
            f"major:minor={raw.get('maj:min') or 'unknown'}"
        )
        return Device(
            id=str(raw["path"]),
            name=str(raw.get("model") or raw["path"]).strip(),
            size=int(raw.get("size", 0)),
            removable=removable,
            system=system,
            readonly=bool(raw.get("ro")),
            mounts=mounts,
            identity=identity,
            details=details,
        )

    def list_devices(self) -> list[Device]:
        return [self._convert(raw) for raw in sd_card.inventory()]

    def backup(self, device: Device, target: Path, progress: Progress = None) -> Path:
        safe_device(device)
        target = Path(target).expanduser().resolve()
        self.assert_storage_separate(target, device)
        if not target.parent.is_dir():
            raise ValueError(f"Output folder does not exist: {target.parent}")
        if target.exists():
            raise ValueError(f"Backup folder already exists: {target}")
        partial = target.with_name("." + target.name + ".partial")
        if partial.exists():
            raise ValueError(f"Partial backup already exists: {partial}")
        sd_card.check_tools(["dd"])
        command = sd_card.privileged([
            "dd",
            f"if={device.id}",
            "bs=16M",
            "iflag=fullblock",
            "status=progress",
        ])
        _progress(progress, f"Reading {device.id}", 0, device.size)
        with partial.open("xb") as output:
            sd_card.run(command, stdout=output)
        return _finish_backup(partial, target, device, self.name, progress)

    def restore(
        self,
        image: Path,
        device: Device,
        report: dict[str, object],
        progress: Progress = None,
    ) -> None:
        current = self.recheck(device, writing=True)
        image = Path(image).expanduser().resolve()
        self.assert_storage_separate(image, current)
        size = int(report["expected_size"])
        expected = str(report["expected_hash"])
        if size > current.size:
            raise ValueError(
                f"Image restores {format_size(size)} and exceeds the card capacity "
                f"of {current.display_size}."
            )
        sd_card.check_tools(["dd"])
        _progress(progress, f"Writing {current.id}", 0, size)
        command = sd_card.privileged([
            "dd",
            f"of={current.id}",
            "bs=4M",
            "iflag=fullblock",
            "conv=fsync",
            "status=progress",
        ])
        process = subprocess.Popen(command, stdin=subprocess.PIPE)
        written = 0
        try:
            with sd_card.image_reader(image) as source:
                for chunk in iter(lambda: source.read(CHUNK), b""):
                    assert process.stdin is not None
                    process.stdin.write(chunk)
                    written += len(chunk)
                    _progress(progress, "Writing image", written, size)
            assert process.stdin is not None
            process.stdin.close()
            if process.wait() != 0:
                raise ValueError("Card write failed; do not use this card until it is restored again.")
        except BaseException:
            if process.stdin and not process.stdin.closed:
                process.stdin.close()
            process.terminate()
            process.wait()
            raise
        _progress(progress, "Reading card back", 0, size)
        read_command = sd_card.privileged([
            "dd",
            f"if={current.id}",
            "bs=4M",
            "iflag=count_bytes",
            f"count={size}",
            "status=none",
        ])
        reader = subprocess.Popen(read_command, stdout=subprocess.PIPE)
        observed, count = hashlib.sha256(), 0
        try:
            assert reader.stdout is not None
            for chunk in iter(lambda: reader.stdout.read(CHUNK), b""):
                observed.update(chunk)
                count += len(chunk)
                _progress(progress, "Verifying card", count, size)
        finally:
            if reader.stdout:
                reader.stdout.close()
            returncode = reader.wait()
        if returncode or count != size or observed.hexdigest() != expected:
            raise ValueError("Read-back verification failed; do not boot this card.")
        _progress(progress, "Restore and read-back verified", size, size)


class DarwinBackend(Backend):
    name = "macos"

    @staticmethod
    def parse_listing(listing: dict, info_by_id: dict[str, dict]) -> list[Device]:
        devices: list[Device] = []
        for entry in listing.get("AllDisksAndPartitions", []):
            identifier = str(entry.get("DeviceIdentifier") or "")
            if not re.fullmatch(r"disk\d+", identifier):
                continue
            info = info_by_id.get(identifier, {})
            if not info.get("WholeDisk", True):
                continue
            size = int(info.get("TotalSize") or info.get("DiskSize") or 0)
            removable_value = _compact(info.get("Removable") or "")
            internal = bool(info.get("Internal"))
            virtual = bool(info.get("Virtual"))
            removable = removable_value.lower() == "removable" and not internal and not virtual
            system = internal or virtual or identifier == "disk0"
            writable = str(info.get("Writable", "")).lower() != "no"
            write_status = _compact(info.get("Write Status") or "").lower()
            readonly = (not writable) or write_status.startswith("read-only")
            mounts = []
            for part in list(entry.get("Partitions") or []) + list(entry.get("APFSVolumes") or []):
                mount = part.get("MountPoint")
                if mount:
                    mounts.append(str(mount))
            whole_mount = info.get("MountPoint")
            if whole_mount and str(whole_mount) not in mounts:
                mounts.append(str(whole_mount))
            identity = "|".join(
                str(value)
                for value in (identifier, size, info.get("DiskUUID", ""), info.get("SerialNumber", ""))
            )
            details = (
                f"node={info.get('DeviceNode') or '/dev/' + identifier} "
                f"removable={removable_value or 'unknown'} internal={internal}"
            )
            devices.append(
                Device(
                    id=identifier,
                    name=_compact(info.get("MediaName") or info.get("DeviceNode") or identifier),
                    size=size,
                    removable=removable,
                    system=system,
                    readonly=readonly,
                    mounts=tuple(mounts),
                    identity=identity,
                    details=details,
                )
            )
        return devices

    def list_devices(self) -> list[Device]:
        listing = plistlib.loads(subprocess.check_output(["diskutil", "list", "-plist"]))
        info_by_id: dict[str, dict] = {}
        for entry in listing.get("AllDisksAndPartitions", []):
            identifier = str(entry.get("DeviceIdentifier") or "")
            if re.fullmatch(r"disk\d+", identifier):
                info_by_id[identifier] = plistlib.loads(
                    subprocess.check_output(["diskutil", "info", "-plist", identifier])
                )
        return self.parse_listing(listing, info_by_id)

    @staticmethod
    def _admin_shell(command: str) -> str:
        script = "do shell script " + json.dumps(command, ensure_ascii=False) + " with administrator privileges"
        result = subprocess.run(["osascript", "-e", script], check=True, text=True, capture_output=True)
        return result.stdout.strip()

    @staticmethod
    def _node(identifier: str) -> str:
        if not re.fullmatch(r"disk\d+", identifier):
            raise ValueError(f"Unsupported macOS disk identifier: {identifier}")
        return "/dev/r" + identifier

    def backup(self, device: Device, target: Path, progress: Progress = None) -> Path:
        safe_device(device)
        target = Path(target).expanduser().resolve()
        self.assert_storage_separate(target, device)
        if not target.parent.is_dir():
            raise ValueError(f"Output folder does not exist: {target.parent}")
        if target.exists():
            raise ValueError(f"Backup folder already exists: {target}")
        partial = target.with_name("." + target.name + ".partial")
        if partial.exists():
            raise ValueError(f"Partial backup already exists: {partial}")
        with partial.open("xb"):
            pass
        command = (
            f"dd if={shlex.quote(self._node(device.id))} "
            f"of={shlex.quote(str(partial))} bs=4m && sync"
        )
        _progress(progress, f"Reading {device.id}", 0, device.size)
        self._admin_shell(command)
        return _finish_backup(partial, target, device, self.name, progress)

    def restore(
        self,
        image: Path,
        device: Device,
        report: dict[str, object],
        progress: Progress = None,
    ) -> None:
        current = self.recheck(device, writing=True)
        image = Path(image).expanduser().resolve()
        self.assert_storage_separate(image, current)
        size = int(report["expected_size"])
        expected = str(report["expected_hash"])
        if size > current.size:
            raise ValueError(
                f"Image restores {format_size(size)} and exceeds the card capacity "
                f"of {current.display_size}."
            )
        _progress(progress, "Preparing verified raw image", 0, size)
        with tempfile.TemporaryDirectory(prefix="pixeagle-sd-cloner-") as folder:
            raw = Path(folder) / "verified.img"
            observed = hashlib.sha256()
            written = 0
            with raw.open("xb") as output, sd_card.image_reader(image) as source:
                for chunk in iter(lambda: source.read(CHUNK), b""):
                    output.write(chunk)
                    observed.update(chunk)
                    written += len(chunk)
            if written != size or observed.hexdigest() != expected:
                raise ValueError("Decompressed image does not match its verified digest.")
            node = self._node(current.id)
            write_command = f"dd if={shlex.quote(str(raw))} of={shlex.quote(node)} bs=4m && sync"
            _progress(progress, f"Writing {current.id}", 0, size)
            self._admin_shell(write_command)
            blocks = max(1, (size + 4 * 1024**2 - 1) // (4 * 1024**2))
            read_command = (
                f"dd if={shlex.quote(node)} bs=4m count={blocks} 2>/dev/null "
                f"| head -c {size} | shasum -a 256"
            )
            _progress(progress, "Reading card back", 0, size)
            output = self._admin_shell(read_command)
            fields = output.split()
            if not fields or fields[0].lower() != expected:
                raise ValueError("Read-back verification failed; do not boot this card.")
        _progress(progress, "Restore and read-back verified", size, size)


class WindowsBackend(Backend):
    name = "windows"

    @staticmethod
    def parse_json(payload: str | list | dict) -> list[Device]:
        data = json.loads(payload) if isinstance(payload, str) else payload
        if isinstance(data, dict):
            wrapped = data.get("disks") or data.get("Disks")
            data = wrapped if wrapped is not None else [data]
        if isinstance(data, dict):
            data = [data]
        devices: list[Device] = []
        for item in data or []:
            if not isinstance(item, dict):
                continue
            number = item.get("id") or item.get("Id")
            if number is None:
                number = item.get("Number")
                if number is not None:
                    number = f"PhysicalDrive{number}"
            if number is None:
                continue
            name = str(item.get("name") or item.get("FriendlyName") or number)
            size = int(item.get("size") or item.get("Size") or 0)
            system = bool(item.get("system") or item.get("IsSystem") or item.get("IsBoot"))
            readonly = bool(item.get("readonly") or item.get("ReadOnly"))
            bus = str(item.get("bus") or item.get("BusType") or "")
            media = str(item.get("media") or item.get("MediaType") or "")
            operational = str(item.get("operational") or item.get("OperationalStatus") or "")
            serial = str(item.get("serial") or item.get("SerialNumber") or "")
            removable = "REMOVABLE" in media.upper() or bus.upper() in ("SD", "USB")
            mounts = tuple(str(value) for value in (item.get("mounts") or []) if value)
            identity = "|".join(str(value) for value in (number, size, serial, name, media))
            details = (
                f"bus={bus or 'unknown'} media={media or 'unknown'} "
                f"status={operational or 'unknown'}"
            )
            devices.append(
                Device(
                    id=str(number),
                    name=name,
                    size=size,
                    removable=removable,
                    system=system,
                    readonly=readonly,
                    mounts=mounts,
                    identity=identity,
                    details=details,
                )
            )
        return devices

    def list_devices(self) -> list[Device]:
        script = r"""
$rows = @()
$physicalDisks = @()
try { $physicalDisks = @(Get-PhysicalDisk) } catch {}
foreach ($d in Get-Disk) {
  $media = ""
  $physical = $physicalDisks | Where-Object { $_.Size -eq $d.Size -and $_.FriendlyName -eq $d.FriendlyName } | Select-Object -First 1
  if ($physical) { $media = [string]$physical.MediaType }
  $letters = @()
  try {
    foreach ($p in @(Get-Partition -DiskNumber $d.Number -ErrorAction Stop)) {
      if ($p.DriveLetter) { $letters += "$($p.DriveLetter):\" }
      foreach ($access in @($p.AccessPaths)) { if ($access) { $letters += [string]$access } }
      if ($p.MountPoint) { $letters += [string]$p.MountPoint }
    }
  } catch {}
  try {
    foreach ($v in @(Get-Volume | Where-Object { $_.DiskNumber -eq $d.Number })) {
      if ($v.DriveLetter) { $letters += "$($v.DriveLetter):\" }
      if ($v.Path) { $letters += [string]$v.Path }
    }
  } catch {}
  $letters = @($letters | Where-Object { $_ } | Select-Object -Unique)
  $rows += [pscustomobject]@{
    id = "PhysicalDrive$($d.Number)"
    name = [string]$d.FriendlyName
    size = [int64]$d.Size
    system = [bool](($d.IsSystem -eq $true) -or ($d.IsBoot -eq $true))
    readonly = [bool]($d.ReadOnly -eq $true)
    bus = [string]$d.BusType
    media = $media
    operational = [string]$d.OperationalStatus
    serial = [string]$d.SerialNumber
    mounts = $letters
  }
}
$rows | ConvertTo-Json -Compress
"""
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            check=True,
            text=True,
            capture_output=True,
        )
        return self.parse_json(result.stdout.strip() or "[]")

    @staticmethod
    def _device_path(identifier: str) -> str:
        if not re.fullmatch(r"PhysicalDrive\d+", identifier):
            raise ValueError(f"Unsupported Windows disk identifier: {identifier}")
        return "\\\\.\\" + identifier

    def backup(self, device: Device, target: Path, progress: Progress = None) -> Path:
        safe_device(device)
        target = Path(target).expanduser().resolve()
        self.assert_storage_separate(target, device)
        if not target.parent.is_dir():
            raise ValueError(f"Output folder does not exist: {target.parent}")
        if target.exists():
            raise ValueError(f"Backup folder already exists: {target}")
        partial = target.with_name("." + target.name + ".partial")
        if partial.exists():
            raise ValueError(f"Partial backup already exists: {partial}")
        _progress(progress, f"Reading {device.id}", 0, device.size)
        with open(self._device_path(device.id), "rb", buffering=0) as source, partial.open("xb") as output:
            source.seek(0)
            written = 0
            while written < device.size:
                chunk = source.read(min(CHUNK, device.size - written))
                if not chunk:
                    break
                output.write(chunk)
                written += len(chunk)
                _progress(progress, "Reading card", written, device.size)
        if written != device.size:
            raise ValueError("Read size differs from the card capacity; the partial image was retained.")
        return _finish_backup(partial, target, device, self.name, progress)

    def restore(
        self,
        image: Path,
        device: Device,
        report: dict[str, object],
        progress: Progress = None,
    ) -> None:
        current = self.recheck(device, writing=True)
        image = Path(image).expanduser().resolve()
        self.assert_storage_separate(image, current)
        size = int(report["expected_size"])
        expected = str(report["expected_hash"])
        if size > current.size:
            raise ValueError(
                f"Image restores {format_size(size)} and exceeds the card capacity "
                f"of {current.display_size}."
            )
        _progress(progress, f"Writing {current.id}", 0, size)
        with sd_card.image_reader(image) as source:
            written = 0
            with open(self._device_path(current.id), "r+b", buffering=0) as destination:
                destination.seek(0)
                for chunk in iter(lambda: source.read(CHUNK), b""):
                    destination.write(chunk)
                    written += len(chunk)
                    _progress(progress, "Writing image", written, size)
                destination.flush()
                os.fsync(destination.fileno())
        if written != size:
            raise ValueError("Image write size differs from the verified image.")
        observed = hashlib.sha256()
        _progress(progress, "Reading card back", 0, size)
        with open(self._device_path(current.id), "rb", buffering=0) as source:
            source.seek(0)
            count = _hash_stream(source, observed, size)
        if count != size or observed.hexdigest() != expected:
            raise ValueError("Read-back verification failed; do not boot this card.")
        _progress(progress, "Restore and read-back verified", size, size)


def get_backend() -> Backend:
    if sys.platform.startswith("linux"):
        return LinuxBackend()
    if sys.platform == "darwin":
        return DarwinBackend()
    if sys.platform == "win32":
        return WindowsBackend()
    raise ValueError(f"Unsupported platform: {sys.platform}")


def all_backends() -> tuple[Backend, ...]:
    return (LinuxBackend(), DarwinBackend(), WindowsBackend())


def check_tool_dependencies() -> list[str]:
    missing = []
    if sys.platform.startswith("linux"):
        for tool in ("dd", "lsblk", "findmnt", "udevadm"):
            if shutil.which(tool) is None:
                missing.append(tool)
    elif sys.platform == "darwin":
        for tool in ("diskutil", "dd", "shasum", "osascript", "head"):
            if shutil.which(tool) is None:
                missing.append(tool)
    elif sys.platform == "win32":
        if shutil.which("powershell") is None:
            missing.append("powershell")
    return missing
