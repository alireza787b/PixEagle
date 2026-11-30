import asyncio
import errno
import hashlib
import lzma
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from tools.sd_clone import imaging, linux_disks


class FileCards:
    """Exercise the real imaging operations on regular test files."""

    def __init__(self):
        self.writes = []
        self.corrupt_readback = False

    def separate_storage(self, path, card):
        assert path != card.path

    @contextmanager
    def open_card(self, card, *, write):
        if write:
            self.writes.append(card.path)
        with card.path.open("r+b" if write else "rb") as disk:
            yield disk

    def readback(self, file, card, size, progress, cancel):
        file.seek(0)
        data = file.read(size)
        if self.corrupt_readback:
            data = b"\0" + data[1:]
        return imaging.ImageInfo(len(data), hashlib.sha256(data).hexdigest())


def card_file(directory, name, data):
    path = directory / name
    path.write_bytes(data)
    return SimpleNamespace(path=path, size=len(data), sector_size=512)


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.setattr(imaging, "RESERVE", 0)
    monkeypatch.setattr(imaging, "CHUNK", 4096)
    return FileCards()


def quiet(*_):
    pass


@pytest.mark.parametrize("compressed", [False, True])
def test_create_and_restore_exact_bytes(tmp_path, adapter, compressed):
    original = b"Raspberry Pi" * 1024
    source = card_file(tmp_path, "source.card", original)
    spare = card_file(tmp_path, "spare.card", bytes(len(original) + 512))
    image = tmp_path / "backup.img"
    info = imaging.create(adapter, source, image, quiet, Event())
    assert image.read_bytes() == original
    assert (tmp_path / "backup.img.sha256").read_text() == f"{info.digest}  backup.img\n"

    if compressed:
        archive = tmp_path / "backup.img.xz"
        assert imaging.compress(image, archive, quiet, Event()) == info
        assert lzma.decompress(archive.read_bytes()) == original
        image = archive

    phases = set()
    assert imaging.restore(adapter, spare, image, True, lambda stage, *_: phases.add(stage), Event()) == info
    assert spare.path.read_bytes() == original + bytes(512)
    assert source.path.read_bytes() == original
    assert adapter.writes == [spare.path]
    assert "Writing card" in phases


@pytest.mark.parametrize("failure", ["undersized", "truncated", "junk", "checksum"])
def test_invalid_images_never_open_destination(tmp_path, adapter, failure):
    data = b"X" * 8192
    spare = card_file(tmp_path, "spare.card", bytes(4096 if failure == "undersized" else 8192))
    image = tmp_path / "backup.img.xz"
    packed = lzma.compress(data)
    if failure == "truncated":
        packed = packed[:-4]
    if failure == "junk":
        packed += b"unexpected"
    if failure == "checksum":
        (tmp_path / "backup.img.xz.sha256").write_text(f"{'0' * 64}  backup.img.xz\n")
    image.write_bytes(packed)

    with pytest.raises((imaging.ImageError, lzma.LZMAError)):
        imaging.restore(adapter, spare, image, True, quiet, Event())

    assert not adapter.writes


def test_trailing_data_after_exact_xz_block_is_rejected(tmp_path, adapter, monkeypatch):
    packed = lzma.compress(b"a" * 4096)
    monkeypatch.setattr(imaging, "CHUNK", len(packed))
    spare = card_file(tmp_path, "spare.card", bytes(4096))
    image = tmp_path / "backup.img.xz"
    image.write_bytes(packed + b"junk")
    with pytest.raises(imaging.ImageError, match="beyond the image"):
        imaging.restore(adapter, spare, image, True, quiet, Event())
    assert not adapter.writes


def test_create_preserves_existing_image_and_cleans_up_cancel(tmp_path, adapter):
    source = card_file(tmp_path, "source.card", b"X" * 8192)
    output = tmp_path / "backup.img"
    output.write_bytes(b"previous image")
    with pytest.raises(imaging.ImageError, match="already in use"):
        imaging.create(adapter, source, output, quiet, Event())
    assert output.read_bytes() == b"previous image"

    cancel = Event()
    pending = tmp_path / "canceled.img"

    def stop_after_first_block(stage, done, _total):
        if stage == "Reading card" and done:
            cancel.set()

    with pytest.raises(imaging.Cancelled):
        imaging.create(adapter, source, pending, stop_after_first_block, cancel)
    assert not list(tmp_path.glob("canceled*"))
    assert source.path.read_bytes() == b"X" * 8192


def test_failed_readback_reports_that_rewrite_is_needed(tmp_path, adapter):
    spare = card_file(tmp_path, "spare.card", bytes(4096))
    image = tmp_path / "backup.img"
    image.write_bytes(b"X" * 4096)
    adapter.corrupt_readback = True
    with pytest.raises(imaging.ImageError, match="spare card needs to be written again"):
        imaging.restore(adapter, spare, image, True, quiet, Event())


def test_card_io_error_identifies_the_reader(tmp_path, adapter, monkeypatch):
    spare = card_file(tmp_path, "spare.card", bytes(4096))
    image = tmp_path / "backup.img"
    image.write_bytes(b"X" * 4096)

    def io_failure(*_):
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(adapter, "readback", io_failure)
    with pytest.raises(imaging.ImageError, match="a different reader"):
        imaging.restore(adapter, spare, image, True, quiet, Event())


@pytest.mark.parametrize("use_xz", [False, True])
def test_resized_copy_keeps_full_backup_and_restores_to_smaller_spare(tmp_path, adapter, use_xz):
    original = b"A" * 8192
    image = tmp_path / "full.img"
    image.write_bytes(original)
    archive = tmp_path / ("full-shrunk.img.xz" if use_xz else "full-shrunk.img")
    spare = card_file(tmp_path, "spare.card", bytes(4096))

    class Resizer:
        def validate_pi_image(self, path):
            assert path == image

        def resize_pi_image(self, copy):
            assert copy != image and copy.read_bytes() == original
            with copy.open("r+b") as file:
                file.truncate(4096)

    info = imaging.shrink(Resizer(), image, archive, quiet, Event(), use_xz=use_xz)
    assert info.size == 4096
    assert image.read_bytes() == original
    assert not list(tmp_path.glob(".pixeagle-shrink-*"))
    assert imaging.restore(adapter, spare, archive, True, quiet, Event()) == info
    assert spare.path.read_bytes() == original[:4096]


def test_capacity_preview_uses_uncompressed_bytes(tmp_path):
    raw = tmp_path / "full.img"
    archive = tmp_path / "full.img.xz"
    data = bytes(32768)
    raw.write_bytes(data)
    archive.write_bytes(lzma.compress(data))
    assert archive.stat().st_size < raw.stat().st_size
    disks = linux_disks.LinuxDisks()
    assert disks.image_size_hint(raw) == len(data)
    if Path("/usr/bin/xz").exists():
        assert disks.image_size_hint(archive) == len(data)


@pytest.mark.parametrize(("ejectable", "shared", "expected"), [
    (True, True, ["Eject"]),
    (False, False, ["PowerOff"]),
    (False, True, []),
])
def test_eject_preserves_other_slots_of_the_reader(monkeypatch, ejectable, shared, expected):
    def properties(**values):
        return {key: SimpleNamespace(value=value) for key, value in values.items()}

    @asynccontextmanager
    async def disk_bus():
        yield None

    async def unmount(_bus, _card):
        drives = {
            "/drive/target": {linux_disks.DRIVE: properties(
                Ejectable=ejectable, CanPowerOff=True, SiblingId="reader", MediaAvailable=True,
            )},
            "/drive/other": {linux_disks.DRIVE: properties(
                SiblingId="reader", MediaAvailable=shared,
            )},
        }
        return ("/block/card", {linux_disks.BLOCK: properties(Drive="/drive/target")}), drives

    called = []

    async def call(_bus, path, _interface, method, *_args):
        assert path == "/drive/target"
        called.append(method)

    monkeypatch.setattr(linux_disks, "_disk_bus", disk_bus)
    monkeypatch.setattr(linux_disks, "_unmount_card", unmount)
    monkeypatch.setattr(linux_disks, "_call", call)
    asyncio.run(linux_disks._eject_device(object()))
    assert called == expected


def test_internal_and_unallocated_devices_are_excluded():
    assert linux_disks._safe_card({"type": "loop", "size": 4096}) is None
    assert linux_disks._safe_card({"type": "disk", "size": 0}) is None
    assert linux_disks._safe_card({
        "type": "disk", "size": 1_000_000, "kname": "/dev/nvme0n1", "rm": False, "tran": "nvme",
    }) is None
