#!/usr/bin/env python3
"""Show a local simulator monitor feed in QGC without routing commands back."""

import select
import socket
import sys


def monitor(feed, listener):
    """Serve one observer at a time. Never queue data for a future observer."""
    client = None
    try:
        while True:
            readable, _, _ = select.select([feed, listener] + ([client] if client else []), [], [])
            if listener in readable:
                candidate, _ = listener.accept()
                if client:
                    candidate.close()
                else:
                    client = candidate
                    client.settimeout(0.25)
                    print("Monitor connected", flush=True)
            try:
                if client in readable and not client.recv(65536):
                    raise ConnectionError
                if feed in readable:
                    packet, source = feed.recvfrom(65535)
                    if client and source[0] == "127.0.0.1" and packet[:1] in (b"\xfe", b"\xfd"):
                        client.sendall(packet)
            except OSError:
                if client is None:
                    raise
                client.close()
                client = None
    finally:
        if client:
            client.close()


def main():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as feed, socket.socket() as listener:
        feed.bind(("127.0.0.1", 12550))
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 15760))
        listener.listen(1)
        print("Local simulator UDP 12550 -> QGC TCP 15760. Read only. Ctrl+C to stop.", flush=True)
        monitor(feed, listener)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        sys.exit(f"Check local monitor ports 12550 and 15760: {exc}")
