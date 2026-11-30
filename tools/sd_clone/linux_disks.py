"""Ubuntu removable-card discovery and exclusive I/O via UDisks2."""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import mmap
import os
import pwd
import stat
import struct
import subprocess
import sys
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path

from .imaging import CHUNK, ImageError, ImageInfo, check_cancel
from .pishrink import pishrink_tool, verified_script

BUS_NAME = "org.freedesktop.UDisks2"
OBJECT_ROOT = "/org/freedesktop/UDisks2"
BLOCK = BUS_NAME + ".Block"
DRIVE = BUS_NAME + ".Drive"
FILESYSTEM = BUS_NAME + ".Filesystem"
BLKGETDISKSEQ = 0x80081280
BLKGETSIZE64 = 0x80081272  # Linux x86-64 / ARM64
BLKSSZGET = 0x1268


@dataclass(frozen=True)
class Card:
    path: str
    device: int
    generation: int
    size: int
    sector_size: int
    name: str
    labels: tuple[str, ...]
    read_only: bool

    @property
    def identity(self) -> tuple[int, int]:
        return self.device, self.generation

    @property
    def title(self) -> str:
        labels = f" | {', '.join(self.labels)}" if self.labels else ""
        return f"{self.name} | {self.size / 1024**3:.2f} GiB | {self.path}{labels}"


def _nodes(node):
    yield node
    for child in node.get("children", []):
        yield from _nodes(child)


def _device_number(value: str) -> int:
    major, minor = map(int, value.split(":"))
    return os.makedev(major, minor)


def _managed_mount(mount: str) -> bool:
    if not mount.startswith("/"):
        return False
    current = Path(mount).resolve()
    user = pwd.getpwuid(os.getuid()).pw_name
    roots = (Path("/media") / user, Path("/run/media") / user)
    return any(root in current.parents for root in roots)


def _safe_card(node) -> Card | None:
    if node["type"] != "disk" or not node["size"]:
        return None
    name = Path(node["kname"]).name
    sysfs = Path("/sys/class/block") / name
    sd_slot = name.startswith("mmcblk") and (sysfs / "device/type").is_file()
    sd_slot = sd_slot and (sysfs / "device/type").read_text().strip() == "SD"
    if not (sd_slot or (node["rm"] and node["tran"] == "usb")):
        return None
    labels = []
    for item in _nodes(node):
        if item["type"] not in {"disk", "part"}:
            return None
        holders = Path("/sys/class/block") / Path(item["kname"]).name / "holders"
        if any(holders.iterdir()):
            return None
        mounts = item.get("mountpoints") or []
        if any(mount and not _managed_mount(mount) for mount in mounts):
            return None
        if item.get("label"):
            labels.append(item["label"])
    return Card(node["path"], _device_number(node["maj:min"]), int((sysfs / "diskseq").read_text()),
                node["size"], node["log-sec"], (node["model"] or "SD card").strip(), tuple(labels), node["ro"])


def _system_tool_env() -> dict[str, str]:
    env = os.environ.copy()
    if getattr(sys, "frozen", False):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original:
            env["LD_LIBRARY_PATH"] = original
    return env


def _inventory() -> dict[Card, dict]:
    raw = subprocess.check_output(
        ["/usr/bin/lsblk", "--json", "--tree", "--paths", "--bytes", "--output",
         "NAME,PATH,KNAME,TYPE,TRAN,SIZE,LOG-SEC,RM,RO,MAJ:MIN,MODEL,LABEL,MOUNTPOINTS"],
        text=True,
        timeout=5,
        env=_system_tool_env(),
    )
    candidates = {}
    for node in json.loads(raw)["blockdevices"]:
        try:
            card = _safe_card(node)
        except (FileNotFoundError, NotADirectoryError):
            # Linux can remove a node between lsblk and sysfs reads.
            continue
        if card is not None:
            candidates[card] = node
    return candidates


def _lookup(card: Card) -> dict:
    node = _inventory().get(card)
    if node is None:
        raise ImageError("The selected card changed or is in use. Refresh and select it again.")
    return node


async def _call(bus, path, interface, member, signature="", body=None):
    from dbus_next import Message, MessageFlag, MessageType

    reply = await asyncio.wait_for(bus.call(Message(
        destination=BUS_NAME, path=path, interface=interface, member=member,
        signature=signature, body=body or [], flags=MessageFlag.ALLOW_INTERACTIVE_AUTHORIZATION,
    )), timeout=90)
    if reply.message_type == MessageType.ERROR:
        detail = str(reply.body[0]) if reply.body else reply.error_name
        raise ImageError(f"Ubuntu could not complete the card operation. {detail}")
    return reply


@asynccontextmanager
async def _disk_bus():
    from dbus_next import BusType
    from dbus_next.aio import MessageBus

    bus = await asyncio.wait_for(MessageBus(bus_type=BusType.SYSTEM, negotiate_unix_fd=True).connect(), timeout=5)
    try:
        yield bus
    finally:
        bus.disconnect()


async def _unmount_card(bus, card: Card):
    reply = await _call(bus, OBJECT_ROOT, "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
    objects = reply.body[0]
    paths = {
        interfaces[BLOCK]["DeviceNumber"].value: (path, interfaces)
        for path, interfaces in objects.items()
        if BLOCK in interfaces
    }
    target = paths.get(card.device)
    if target is None or target[1][BLOCK]["HintSystem"].value:
        raise ImageError("Ubuntu did not identify the selected card as a removable drive.")
    for item in reversed(list(_nodes(_lookup(card)))):
        if not any(item.get("mountpoints") or []):
            continue
        attached = paths.get(_device_number(item["maj:min"]))
        if attached is None or FILESYSTEM not in attached[1]:
            raise ImageError("Close apps using the card, then eject its partitions and try again.")
        _lookup(card)
        await _call(bus, attached[0], FILESYSTEM, "Unmount", "a{sv}", [{}])
    if any(any(item.get("mountpoints") or []) for item in _nodes(_lookup(card))):
        raise ImageError("The card is still mounted. Close open files and try again.")
    return target, objects


async def _open_device(card: Card, write: bool) -> int:
    from dbus_next import Variant

    async with _disk_bus() as bus:
        target, _ = await _unmount_card(bus, card)
        flags = os.O_EXCL | os.O_CLOEXEC
        if write:
            flags |= os.O_SYNC
        options = {"flags": Variant("i", flags)}
        mode = "rw" if write else "r"
        opened = await _call(bus, target[0], BLOCK, "OpenDevice", "sa{sv}", [mode, options])
        index = opened.body[0]
        if not 0 <= index < len(opened.unix_fds):
            raise ImageError("Ubuntu did not return a disk handle.")
        fd = opened.unix_fds[index]
        try:
            os.set_inheritable(fd, False)
        except OSError:
            os.close(fd)
            raise
        return fd


async def _eject_device(card: Card) -> None:
    async with _disk_bus() as bus:
        target, objects = await _unmount_card(bus, card)
        drive_path = target[1][BLOCK]["Drive"].value
        drive = objects.get(drive_path, {}).get(DRIVE)
        if not drive:
            return
        if drive["Ejectable"].value:
            await _call(bus, drive_path, DRIVE, "Eject", "a{sv}", [{}])
            return
        sibling_id = drive["SiblingId"].value
        shared = sibling_id and any(
            path != drive_path and DRIVE in interfaces
            and interfaces[DRIVE]["SiblingId"].value == sibling_id
            and interfaces[DRIVE]["MediaAvailable"].value
            for path, interfaces in objects.items()
        )
        if drive["CanPowerOff"].value and not shared:
            await _call(bus, drive_path, DRIVE, "PowerOff", "a{sv}", [{}])


def _verify_handle(fd: int, card: Card) -> None:
    actual = os.fstat(fd)
    if not stat.S_ISBLK(actual.st_mode) or actual.st_rdev != card.device:
        raise ImageError("Ubuntu opened a different device.")
    generation = struct.unpack("=Q", fcntl.ioctl(fd, BLKGETDISKSEQ, bytes(8)))[0]
    size = struct.unpack("=Q", fcntl.ioctl(fd, BLKGETSIZE64, bytes(8)))[0]
    sector = struct.unpack("=I", fcntl.ioctl(fd, BLKSSZGET, bytes(4)))[0]
    if (generation, size, sector) != (card.generation, card.size, card.sector_size):
        raise ImageError("The card or its capacity changed. Refresh and select the card again.")


def _pi_image_layout(path: Path):
    if not path.is_file():
        raise ImageError("Choose a raw Raspberry Pi image.")
    try:
        raw = subprocess.check_output(
            ["/usr/sbin/sfdisk", "--json", "--", str(path)],
            text=True, stderr=subprocess.PIPE, timeout=5, env=_system_tool_env(),
        )
    except FileNotFoundError as exc:
        raise ImageError("Install Ubuntu's fdisk package to resize Raspberry Pi images.") from exc
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise ImageError("The image's partition table could not be read.") from exc
    table = json.loads(raw)["partitiontable"]
    partitions = table["partitions"]
    if table["label"] != "dos" or table["sectorsize"] != 512 or len(partitions) != 2:
        raise ImageError("Resizing requires a standard Raspberry Pi MBR image with two partitions.")
    boot, root = partitions
    if (boot["type"] not in {"b", "c", "e"} or root["type"] != "83"
            or boot["start"] < 1 or boot["start"] + boot["size"] > root["start"]
            or (root["start"] + root["size"]) * 512 > path.stat().st_size):
        raise ImageError("The Raspberry Pi boot or root partition has an unsupported layout.")
    with path.open("rb") as image:
        image.seek(root["start"] * 512 + 1024)
        superblock = image.read(1024)
    if len(superblock) != 1024 or superblock[56:58] != b"\x53\xef":
        raise ImageError("Resizing requires a Linux ext filesystem in the second partition.")
    log_block_size = struct.unpack_from("<I", superblock, 24)[0]
    block_count = (struct.unpack_from("<I", superblock, 4)[0]
                   + (struct.unpack_from("<I", superblock, 0x150)[0] << 32))
    if log_block_size > 6 or not block_count or block_count * (1024 << log_block_size) > root["size"] * 512:
        raise ImageError("The root filesystem does not fit within its partition.")
    return table["id"], boot["start"], boot["size"], boot["type"], root["start"], block_count


class LinuxDisks:
    def cards(self) -> list[Card]:
        return sorted(_inventory(), key=lambda card: card.path)

    def eject(self, card: Card) -> None:
        asyncio.run(_eject_device(card))

    def image_size_hint(self, path: Path) -> int | None:
        if not path.is_file():
            raise ImageError("Choose an existing image file.")
        if path.suffix.lower() == ".img":
            size = path.stat().st_size
        elif path.name.lower().endswith(".img.xz"):
            try:
                result = subprocess.run(
                    ["/usr/bin/xz", "--robot", "--list", "--", str(path)],
                    text=True, capture_output=True, timeout=3, env=_system_tool_env(),
                )
            except (FileNotFoundError, subprocess.TimeoutExpired):
                return None
            if result.returncode:
                raise ImageError("The XZ archive could not be read. Choose a completed archive.")
            summary = next((line.split("\t") for line in result.stdout.splitlines()
                            if line.startswith("totals\t")), ())
            size = int(summary[4]) if len(summary) > 4 else 0
        else:
            raise ImageError("Choose a completed .img or .img.xz file.")
        if size <= 0:
            raise ImageError("The image is empty.")
        return size

    def validate_pi_image(self, path: Path) -> None:
        _pi_image_layout(path)

    def resize_pi_image(self, copy: Path) -> None:
        before = _pi_image_layout(copy)
        script = verified_script(pishrink_tool().read_bytes())
        command = ["/usr/bin/bash", "-s", "--", "-n", "-v", str(copy)]
        if os.geteuid() != 0:
            command.insert(0, "/usr/bin/pkexec")
        result = subprocess.run(command, input=script, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                cwd=copy.parent, env=_system_tool_env())
        if result.returncode in {126, 127} and command[0] == "/usr/bin/pkexec":
            raise ImageError("Ubuntu did not authorize PiShrink. Try again to approve the resize.")
        if result.returncode:
            detail = result.stdout.decode("utf-8", errors="replace").splitlines()
            tail = next((line for line in reversed(detail) if "ERROR" in line), "")
            raise ImageError(f"PiShrink could not resize the image. {tail}".strip())
        after = _pi_image_layout(copy)
        if after[:-1] != before[:-1] or after[-1] >= before[-1]:
            raise ImageError("The resized copy did not preserve the expected partition layout.")

    def separate_storage(self, path: Path, card: Card) -> None:
        node = _lookup(card)
        storage = path if path.exists() else path.parent
        devices = {_device_number(item["maj:min"]) for item in _nodes(node)}
        if storage.stat().st_dev in devices:
            raise ImageError("The image must be stored on another drive.")
        for item in _nodes(node):
            for mount in item.get("mountpoints") or []:
                if mount and Path(mount).resolve() in (storage.resolve(), *storage.resolve().parents):
                    raise ImageError("The image must be stored on another drive.")

    @contextmanager
    def open_card(self, card: Card, *, write: bool):
        if write and card.read_only:
            raise ImageError("This card is write-protected.")
        fd = asyncio.run(_open_device(card, write))
        try:
            _verify_handle(fd, card)
        except BaseException:
            os.close(fd)
            raise
        # Coalesce smaller decoder reads before the kernel's synchronous write.
        with os.fdopen(fd, "r+b" if write else "rb", buffering=CHUNK if write else 0) as file:
            yield file
            _verify_handle(fd, card)

    def readback(self, file, card, size, progress, cancel) -> ImageInfo:
        fd = file.fileno()
        _verify_handle(fd, card)
        flags = fcntl.fcntl(fd, fcntl.F_GETFL)
        digest = hashlib.sha256()
        progress("Reading card back", 0, size)
        # Reuse the exclusive handle but bypass the kernel's write cache for verification.
        fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_DIRECT)
        try:
            with mmap.mmap(-1, CHUNK) as aligned:
                offset = 0
                while offset < size:
                    check_cancel(cancel)
                    length = min(CHUNK, size - offset)
                    with memoryview(aligned)[:length] as buffer:
                        count = os.preadv(fd, [buffer], offset)
                        if count != length:
                            raise ImageError("The card returned an incomplete verification block.")
                        digest.update(buffer)
                    offset += count
                    progress("Reading card back", offset, size)
        finally:
            fcntl.fcntl(fd, fcntl.F_SETFL, flags)
        _verify_handle(fd, card)
        return ImageInfo(size, digest.hexdigest())
