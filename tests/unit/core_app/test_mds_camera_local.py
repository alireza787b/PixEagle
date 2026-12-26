"""Use kernel Unix-socket credentials while isolating the system manager fixtures."""

import asyncio
import json
import os
from pathlib import Path
import socket
import struct
from uuid import uuid4

import pytest

from classes import mds_camera_local as transport


pytestmark = pytest.mark.skipif(
    not hasattr(socket, "SO_PEERCRED") or os.getuid() == 0,
    reason="Linux non-root service credentials",
)


@pytest.fixture
def local_address(monkeypatch):
    address = f"\0mds-pixeagle-test-{uuid4().hex}"
    monkeypatch.setattr(transport, "_SOCKET_ADDRESS", address)
    group = Path("/proc/self/cgroup").read_text().strip().removeprefix("0::")
    monkeypatch.setattr(transport, "_unit_snapshot", lambda *_: (os.getuid(), os.getpid(), group, "1" * 32))
    return address


def _frame(body):
    return struct.pack("!I", len(body)) + body


async def _reply(address, request):
    async with asyncio.timeout(2):
        reader, writer = await asyncio.open_unix_connection(address)
        try:
            writer.write(request)
            await writer.drain()
            writer.write_eof()
            return await reader.read()
        except (BrokenPipeError, ConnectionResetError):
            return b""
        finally:
            writer.close()


async def _describe(request):
    assert request == {"operation": "describe"}
    return {"instance": "cam-1"}


@pytest.mark.asyncio
async def test_server_uses_one_verified_local_exchange(local_address):
    async with transport.serve(_describe):
        reply = await _reply(local_address, _frame(b'{"operation":"describe"}'))
        assert struct.unpack("!I", reply[:4]) == (len(reply[4:]),)
        assert json.loads(reply[4:]) == {"instance": "cam-1"}
    with pytest.raises(ConnectionRefusedError):
        await asyncio.open_unix_connection(local_address)


@pytest.mark.asyncio
@pytest.mark.parametrize("wire_message", [
    b"\x00\x00\x10\x01", _frame(b'{"operation":"one","operation":"two"}'),
    _frame(b'{"operation":"desc","v":NaN}'), _frame(b'{"operation":"desc","v":1e999}'),
    _frame(b'[]'), _frame(b'{"operation":"describe"}') + b"x",
])
async def test_server_rejects_bad_frame_before_dispatch(local_address, wire_message):
    called = []

    async def handler(payload):
        called.append(payload)
        return {}

    async with transport.serve(handler):
        assert await _reply(local_address, wire_message) == b""
    assert not called


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["invocation", "uid", "main_pid", "cgroup"])
async def test_wrong_service_is_rejected_before_dispatch(local_address, change, monkeypatch):
    called = []
    group = Path("/proc/self/cgroup").read_text().strip().removeprefix("0::")
    current = (os.getuid(), os.getpid(), group, "1" * 32)
    match change:
        case "uid":
            changed = (os.getuid() + 1, os.getpid(), group, "1" * 32)
        case "main_pid":
            changed = (os.getuid(), os.getpid() + 1, group, "1" * 32)
        case "cgroup":
            changed = (os.getuid(), os.getpid(), "/system.slice/coordinator.service", "1" * 32)
        case "invocation":
            changed = (os.getuid(), os.getpid(), group, "2" * 32)
    snapshots = iter((current, changed) if change == "invocation" else (changed,))
    monkeypatch.setattr(transport, "_unit_snapshot", lambda *_: next(snapshots))

    async def handler(payload):
        called.append(payload)
        return {}

    async with transport.serve(handler):
        assert await _reply(local_address, _frame(b'{"operation":"describe"}')) == b""
    assert not called


@pytest.mark.asyncio
async def test_server_stop_closes_a_pending_handshake(local_address, monkeypatch):
    checked = asyncio.Event()
    loop = asyncio.get_running_loop()
    validate = transport._check_peer

    def signal_check(*args, **kwargs):
        result = validate(*args, **kwargs)
        loop.call_soon_threadsafe(checked.set)
        return result

    monkeypatch.setattr(transport, "_check_peer", signal_check)
    async with asyncio.timeout(2):
        async with transport.serve(_describe):
            reader, writer = await asyncio.open_unix_connection(local_address)
            await checked.wait()
        try:
            assert await reader.read() == b""
        finally:
            writer.close()


@pytest.mark.asyncio
async def test_server_bounds_concurrent_partial_requests(local_address, monkeypatch):
    checked = asyncio.Event()
    loop = asyncio.get_running_loop()
    validate = transport._check_peer
    accepting = []

    def signal_check(*args, **kwargs):
        result = validate(*args, **kwargs)
        if kwargs.get("expected") is None:
            loop.call_soon_threadsafe(notice)
        return result

    def notice():
        accepting.append(True)
        if len(accepting) == 2:
            checked.set()

    monkeypatch.setattr(transport, "_check_peer", signal_check)
    async with asyncio.timeout(2):
        async with transport.serve(_describe):
            held = [await asyncio.open_unix_connection(local_address) for _ in range(2)]
            try:
                await checked.wait()
                assert await _reply(local_address, _frame(b'{"operation":"describe"}')) == b""
                assert len(accepting) == 2
                reader, writer = held[0]
                writer.write(_frame(b'{"operation":"describe"}'))
                writer.write_eof()
                reply = await reader.read()
                assert json.loads(reply[4:]) == {"instance": "cam-1"}
            finally:
                for _, writer in held:
                    writer.close()
