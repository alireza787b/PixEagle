"""Adapters from the cross-platform cloner backends to the desktop disk interface."""

from __future__ import annotations

import hashlib
import lzma
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from tools.sd_cloner import backends, core

from .imaging import CHUNK, ImageError, ImageInfo, check_cancel


@dataclass(frozen=True)
class Card:
    path: str
    size: int
    sector_size: int
    name: str
    read_only: bool
    identity: str
    labels: tuple[str, ...] = ()

    @property
    def title(self) -> str:
        labels = f" | {', '.join(self.labels)}" if self.labels else ""
        return f"{self.name} | {self.size / 1024**3:.2f} GiB | {self.path}{labels}"


class BackendDisks:
    supports_shrink = False

    def __init__(self, backend: backends.Backend) -> None:
        self.backend = backend

    @staticmethod
    def _card(device: core.Device) -> Card:
        return Card(
            path=device.id,
            size=device.size,
            sector_size=512,
            name=device.name,
            read_only=device.readonly,
            identity=device.identity,
        )

    def cards(self) -> list[Card]:
        cards = []
        for device in self.backend.list_devices():
            if "OFFLINE" in device.details.upper():
                continue
            try:
                core.safe_device(device)
            except ValueError:
                continue
            cards.append(self._card(device))
        return sorted(cards, key=lambda card: card.path)

    def _device(self, card: Card) -> core.Device:
        device = next((item for item in self.backend.list_devices() if item.id == card.path), None)
        if device is None:
            raise ImageError("The selected card changed or is no longer connected.")
        return device

    def separate_storage(self, path: Path, card: Card) -> None:
        try:
            self.backend.assert_storage_separate(path, self._device(card))
        except ValueError as exc:
            raise ImageError(str(exc)) from exc

    @contextmanager
    def open_card(self, card: Card, *, write: bool):
        if write and card.read_only:
            raise ImageError("This card is write-protected.")
        device = self._device(card)
        try:
            self.backend.recheck(device, writing=write)
        except ValueError as exc:
            raise ImageError(str(exc)) from exc
        handle = open(self._device_path(card), "r+b" if write else "rb", buffering=0)
        try:
            handle.seek(0)
            yield handle
        finally:
            handle.close()

    def readback(self, file, card: Card, size: int, progress, cancel) -> ImageInfo:
        check_cancel(cancel)
        file.seek(0)
        digest = hashlib.sha256()
        count = 0
        progress("Reading card back", 0, size)
        while count < size:
            check_cancel(cancel)
            block = file.read(min(CHUNK, size - count))
            if not block:
                raise ImageError("The card returned an incomplete verification block.")
            digest.update(block)
            count += len(block)
            progress("Reading card back", count, size)
        return ImageInfo(size, digest.hexdigest())

    def image_size_hint(self, path: Path) -> int | None:
        path = Path(path)
        if not path.is_file():
            raise ImageError("Choose an existing image file.")
        if path.suffix.lower() == ".img":
            size = path.stat().st_size
        elif path.name.lower().endswith(".img.xz"):
            try:
                size = 0
                with lzma.open(path, "rb") as archive:
                    for block in iter(lambda: archive.read(CHUNK), b""):
                        size += len(block)
            except (OSError, EOFError, lzma.LZMAError) as exc:
                raise ImageError("The XZ archive could not be read. Choose a completed archive.") from exc
        else:
            raise ImageError("Choose a completed .img or .img.xz file.")
        if size <= 0:
            raise ImageError("The image is empty.")
        return size

    def _device_path(self, card: Card) -> str:
        raise NotImplementedError

    def eject(self, card: Card) -> None:
        raise NotImplementedError


class WindowsDisks(BackendDisks):
    def __init__(self) -> None:
        super().__init__(backends.WindowsBackend())

    def _device_path(self, card: Card) -> str:
        return self.backend._device_path(card.path)

    def eject(self, card: Card) -> None:
        number = card.path.removeprefix("PhysicalDrive")
        if not number.isdigit():
            raise ImageError(f"Unsupported Windows disk identifier: {card.path}")
        script = (
            f"$d = Get-Disk -Number {number} -ErrorAction Stop; "
            "if ($d.IsBoot -or $d.IsSystem) { throw 'Refusing to eject a system disk.' }; "
            "$d | Set-Disk -IsOffline $true"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            text=True,
            capture_output=True,
        )
        if result.returncode:
            detail = (result.stderr or result.stdout).strip().splitlines()
            raise ImageError(detail[-1] if detail else "Windows could not eject the card.")


class MacOSDisks(BackendDisks):
    def __init__(self) -> None:
        super().__init__(backends.DarwinBackend())

    def _device_path(self, card: Card) -> str:
        return self.backend._node(card.path)

    def eject(self, card: Card) -> None:
        subprocess.run(["diskutil", "eject", card.path], check=True)
