"""Streaming image operations, independent of device discovery and the desktop."""

from __future__ import annotations

import ctypes
import errno
import hashlib
import lzma
import os
import re
import shutil
import stat
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import BinaryIO, Callable

CHUNK = 4 * 1024 * 1024
RESERVE = 1024**3
Progress = Callable[[str, int, int], None]


class ImageError(Exception):
    """An operation was refused or failed integrity checks."""


class Cancelled(ImageError):
    """An operation was canceled at the next safe boundary."""


@dataclass(frozen=True)
class ImageInfo:
    size: int
    digest: str


def check_cancel(cancel: Event) -> None:
    if cancel.is_set():
        raise Cancelled("Canceled.")


def _signature(file: BinaryIO) -> tuple[int, ...]:
    state = os.fstat(file.fileno())
    if not stat.S_ISREG(state.st_mode):
        raise ImageError("Choose a regular image file.")
    return state.st_dev, state.st_ino, state.st_size, state.st_mtime_ns, state.st_ctime_ns


class _XzImage:
    """Read one XZ stream, rejecting trailing junk and incomplete checksums."""

    def __init__(self, source: BinaryIO):
        self.source = source
        self.decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=256 * 1024**2)
        self.finished = False

    def read(self, size: int) -> bytes:
        if self.finished:
            return b""
        while not self.decoder.eof:
            data = self.source.read(CHUNK) if self.decoder.needs_input else b""
            if self.decoder.needs_input and not data:
                raise ImageError("The compressed archive ends early.")
            block = self.decoder.decompress(data, max_length=size)
            if block:
                return block
        padding = self.decoder.unused_data
        count = 0
        while True:
            if padding.count(0) != len(padding):
                raise ImageError("The archive contains data beyond the image.")
            count += len(padding)
            padding = self.source.read(CHUNK)
            if not padding:
                break
        if count % 4:
            raise ImageError("The archive has invalid padding.")
        self.finished = True
        return b""


def _check_sidecar(path: Path, digest: str) -> None:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.exists():
        return
    with sidecar.open("r", encoding="utf-8") as file:
        line = file.read(4096)
    match = re.fullmatch(r"([a-fA-F0-9]{64})  " + re.escape(path.name) + r"\s*", line)
    if match is None or match[1].lower() != digest:
        raise ImageError("The image does not match its checksum file.")


def _transfer(
    src: BinaryIO,
    dst: BinaryIO | None,
    *,
    phase: str,
    total: int,
    progress: Progress,
    cancel: Event,
    limit: int | None = None,
    position: Callable[[], int] | None = None,
) -> ImageInfo:
    digest = hashlib.sha256()
    count = 0
    progress(phase, 0, total)
    while True:
        check_cancel(cancel)
        data = src.read(CHUNK)
        if not data:
            break
        count += len(data)
        if limit is not None and count > limit:
            raise ImageError("The image exceeds the selected card's capacity.")
        digest.update(data)
        if dst is not None and dst.write(data) != len(data):
            raise ImageError("The destination accepted only part of a data block.")
        progress(phase, position() if position else count, total)
    if not count:
        raise ImageError("The image is empty.")
    return ImageInfo(count, digest.hexdigest())


def _publish(partial: Path, path: Path) -> None:
    if sys.platform == "linux":
        # A same-directory, no-replace rename works on Linux removable filesystems, too.
        rename = ctypes.CDLL(None, use_errno=True).renameat2
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        if rename(-100, os.fsencode(partial), -100, os.fsencode(path), 1) != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error), path)
    else:
        os.rename(partial, path)


def _ensure_space(directory: Path, needed: int) -> None:
    if shutil.disk_usage(directory).free < needed + RESERVE:
        gib = (needed + RESERVE) / 1024**3
        raise ImageError(f"Choose a folder with at least {gib:.1f} GiB free.")


def _output_ready(path: Path, needed: int) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise ImageError("This filename is already in use. Choose a different name.")
    _ensure_space(path.parent, needed)


@contextmanager
def _partial(path: Path):
    partial = path.with_name(path.name + ".partial")
    descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as sink:
            yield partial, sink
    finally:
        partial.unlink(missing_ok=True)


def _finish(partial: Path, path: Path, info: ImageInfo) -> None:
    sidecar = path.with_name(path.name + ".sha256")
    with _partial(sidecar) as (pending, file):
        file.write(f"{info.digest}  {path.name}\n".encode("utf-8"))
        file.flush()
        os.fsync(file.fileno())
        _publish(partial, path)
        _publish(pending, sidecar)


def create(adapter, card, output: Path, progress: Progress, cancel: Event) -> ImageInfo:
    if output.suffix.lower() != ".img":
        raise ImageError("Save the raw image with an .img extension.")
    adapter.separate_storage(output, card)
    _output_ready(output, card.size)
    check_cancel(cancel)
    with _partial(output) as (partial, sink):
        progress("Opening card", 0, 0)
        with adapter.open_card(card, write=False) as source:
            info = _transfer(source, sink, phase="Reading card", total=card.size, progress=progress, cancel=cancel)
        if info.size != card.size:
            raise ImageError("The number of bytes read differs from the card's capacity.")
        progress("Saving image", 0, 0)
        sink.flush()
        os.fsync(sink.fileno())
        with partial.open("rb") as file:
            checked = _transfer(file, None, phase="Checking saved image", total=info.size, progress=progress, cancel=cancel)
        if checked != info:
            raise ImageError("The saved image does not match the bytes read from the card.")
        check_cancel(cancel)
        _finish(partial, output, checked)
    return info


def compress(source: Path, output: Path, progress: Progress, cancel: Event) -> ImageInfo:
    if source.suffix.lower() != ".img" or not output.name.lower().endswith(".img.xz"):
        raise ImageError("Choose a raw .img and save the compressed copy as .img.xz.")
    _output_ready(output, 0)
    with source.open("rb") as src, _partial(output) as (partial, sink):
        before = _signature(src)
        with lzma.LZMAFile(sink, "w", preset=3) as archive:
            phase = "Compressing image"
            digest = hashlib.sha256()
            count = 0
            progress(phase, 0, before[2])
            while True:
                check_cancel(cancel)
                data = src.read(CHUNK)
                if not data:
                    break
                # Leave room on the host even when this card's data is incompressible.
                _ensure_space(output.parent, 2 * CHUNK)
                archive.write(data)
                digest.update(data)
                count += len(data)
                progress(phase, count, before[2])
        if not count or before != _signature(src):
            raise ImageError("The input image is empty or changed during compression.")
        original = ImageInfo(count, digest.hexdigest())
        _check_sidecar(source, original.digest)
        sink.flush()
        os.fsync(sink.fileno())
        with partial.open("rb") as file:
            copy = _transfer(_XzImage(file), None, phase="Checking compressed copy", total=count, progress=progress,
                             cancel=cancel)
        if copy != original:
            raise ImageError("The compressed copy does not match the original image.")
        with partial.open("rb") as file:
            packed = _transfer(file, None, phase="Saving checksum", total=partial.stat().st_size,
                               progress=progress, cancel=cancel)
        check_cancel(cancel)
        _finish(partial, output, packed)
    return original


def shrink(adapter, source: Path, output: Path, progress: Progress, cancel: Event, *, use_xz: bool) -> ImageInfo:
    suffix = ".img.xz" if use_xz else ".img"
    if source.suffix.lower() != ".img" or not output.name.lower().endswith(suffix):
        raise ImageError(f"Choose a raw .img and save the resized copy as {suffix}.")
    adapter.validate_pi_image(source)
    _output_ready(output, source.stat().st_size)
    with TemporaryDirectory(prefix=".pixeagle-shrink-", dir=output.parent) as directory:
        staging = Path(directory) / "copy.img"
        with source.open("rb") as original, staging.open("xb") as copy:
            before = _signature(original)
            info = _transfer(original, copy, phase="Making a resize copy", total=before[2],
                             progress=progress, cancel=cancel)
            if before != _signature(original) or info.size != before[2]:
                raise ImageError("The raw image changed during copying.")
            _check_sidecar(source, info.digest)
            copy.flush()
            os.fsync(copy.fileno())
        check_cancel(cancel)
        progress("Resizing copy with PiShrink", 0, 0)
        adapter.resize_pi_image(staging)
        check_cancel(cancel)
        if staging.stat().st_size >= info.size:
            raise ImageError("PiShrink could not reduce this image.")
        if use_xz:
            return compress(staging, output, progress, cancel)
        with staging.open("rb") as file:
            os.fsync(file.fileno())
            resized = _transfer(file, None, phase="Checking resized image", total=staging.stat().st_size,
                                progress=progress, cancel=cancel)
        check_cancel(cancel)
        _finish(staging, output, resized)
        return resized


@contextmanager
def _payload(file: BinaryIO, compressed: bool):
    file.seek(0)
    if compressed:
        yield _XzImage(file)
    else:
        yield file


def restore(
    adapter, card, image: Path, verify: bool, progress: Progress, cancel: Event,
) -> ImageInfo:
    compressed = image.name.lower().endswith(".img.xz")
    if not compressed and image.suffix.lower() != ".img":
        raise ImageError("Choose a completed .img or .img.xz file.")
    adapter.separate_storage(image, card)
    with image.open("rb") as file:
        before = _signature(file)
        if not compressed and before[2] > card.size:
            raise ImageError("This image is larger than the selected card.")
        if compressed and image.with_name(image.name + ".sha256").exists():
            packed = _transfer(file, None, phase="Checking archive checksum", total=before[2],
                               progress=progress, cancel=cancel)
            _check_sidecar(image, packed.digest)
        with _payload(file, compressed) as source:
            info = _transfer(source, None, phase="Checking image", total=before[2], progress=progress, cancel=cancel,
                             limit=card.size, position=file.tell if compressed else None)
        if not compressed:
            _check_sidecar(image, info.digest)
        if before != _signature(file):
            raise ImageError("The image changed during verification.")
        if info.size % card.sector_size:
            raise ImageError("The image is not aligned to the destination's sector size.")
        check_cancel(cancel)
        progress("Opening spare card", 0, 0)
        started = False
        try:
            with adapter.open_card(card, write=True) as destination:
                check_cancel(cancel)
                if before != _signature(file):
                    raise ImageError("The image changed before writing.")
                started = True
                with _payload(file, compressed) as source:
                    written = _transfer(source, destination, phase="Writing card", total=info.size, progress=progress,
                                        cancel=cancel, limit=info.size)
                progress("Flushing card", 0, 0)
                destination.flush()
                os.fsync(destination.fileno())
                if written != info or before != _signature(file):
                    raise ImageError("The image changed during writing.")
                if verify:
                    observed = adapter.readback(destination, card, info.size, progress, cancel)
                    if observed != info:
                        raise ImageError("The bytes on the card do not match the image.")
                check_cancel(cancel)
        except (OSError, EOFError, lzma.LZMAError, ImageError) as exc:
            if started:
                if isinstance(exc, OSError) and exc.errno in {errno.EIO, errno.ENODEV, errno.ENXIO, errno.ETIMEDOUT}:
                    raise ImageError("The spare card or reader stopped responding. Try a direct USB port "
                                     "or a different reader, then write the image again.") from exc
                raise ImageError(f"{exc} The spare card needs to be written again.") from exc
            raise
    return info
