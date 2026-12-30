"""Loopback byte transport and cleanup without a simulator or network camera."""

import os
import socket
import sys
import threading

import pytest

from scripts.sitl.xplane_video import LocalRelay


@pytest.mark.skipif(os.name == "nt", reason="WSL is the POSIX listener")
def test_relay_disconnects_active_clients_on_exit():
    command = [sys.executable, "-c", "import os; os.write(1, os.read(0, 64)); os.read(0, 1)"]
    with LocalRelay(0, command) as server:
        assert server.server_address[0] == "127.0.0.1"
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            client = socket.create_connection(server.server_address, timeout=3)
            client.sendall(b"\x00\r\n\xff")
            assert client.recv(4, socket.MSG_WAITALL) == b"\x00\r\n\xff"
        finally:
            server.shutdown()
            thread.join(3)
    with client:
        assert client.recv(1) == b""
    assert not server.clients

@pytest.mark.skipif(os.name == "nt", reason="monitor runs in Linux")
def test_monitor_forwards_only_to_viewer():
    from multiprocessing import get_context
    from scripts.sitl.qgc_monitor import monitor

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as feed, socket.socket() as listener:
        feed.bind(("127.0.0.1", 0))
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        worker = get_context("spawn").Process(target=monitor, args=(feed, listener))
        worker.start()
        try:
            with socket.create_connection(listener.getsockname(), timeout=5) as viewer:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as source:
                    source.connect(feed.getsockname())
                    source.send(b"wrong protocol")
                    source.send(b"\xfd\x00\xff")
                    assert viewer.recv(3, socket.MSG_WAITALL) == b"\xfd\x00\xff"
                    viewer.sendall(b"\xfe\x01")
                    source.send(b"\xfe\x02")
                    assert viewer.recv(2, socket.MSG_WAITALL) == b"\xfe\x02"
                    source.settimeout(0.2)
                    with pytest.raises(socket.timeout):
                        source.recv(32)
        finally:
            worker.terminate()
            worker.join(5)
