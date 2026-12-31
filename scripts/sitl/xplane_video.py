#!/usr/bin/env python3
"""Forward one local X-Plane Stream RTSP/TCP port from WSL to Windows."""

import argparse
import os
from pathlib import Path
import shutil
import socket
import socketserver
import subprocess
import sys
import threading

LOOPBACK = "127.0.0.1"


def windows_stream(port):
    """Run on Windows. The binary pipes belong to one WSL viewer."""
    with socket.create_connection((LOOPBACK, port), timeout=5) as stream:
        stream.settimeout(None)

        def publish_requests():
            try:
                while data := os.read(0, 65536):
                    stream.sendall(data)
            except OSError:
                pass
            finally:
                try:
                    stream.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        threading.Thread(target=publish_requests, daemon=True).start()
        while data := stream.recv(65536):
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()


class Viewer(socketserver.BaseRequestHandler):
    def handle(self):
        with self.server.lock:
            if self.server.closing or len(self.server.clients) >= 4:
                return
            self.server.clients.add(self.request)
        try:
            # One binary pipe pair per TCP connection. Never interpret RTSP text.
            with subprocess.Popen(self.server.command, stdin=self.request, stdout=self.request) as child:
                child.wait()
        finally:
            with self.server.lock:
                self.server.clients.discard(self.request)


class LocalRelay(socketserver.ThreadingTCPServer):
    allow_reuse_address = True

    def __init__(self, port, command):
        self.command = command
        self.clients = set()
        self.lock = threading.Lock()
        self.closing = False
        super().__init__((LOOPBACK, port), Viewer)

    def server_close(self):
        # A WSL interop child inherits the socket. Close both directions before
        # waiting for viewer threads, including when Ctrl+C interrupts a read.
        with self.lock:
            self.closing = True
            for client in self.clients:
                try:
                    client.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        super().server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8554, help="RTSP port shown by X-Plane Stream")
    parser.add_argument("--windows-stream", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose an RTSP port between 1024 and 65535.")
    if args.windows_stream:
        if os.name != "nt":
            parser.error("The stream worker runs on Windows.")
        try:
            windows_stream(args.port)
        except ConnectionRefusedError:
            parser.error("Start the Windows RTSP stream and check the port.")
        except (BrokenPipeError, ConnectionResetError):
            pass
        return
    if not shutil.which("wslpath") or not shutil.which("py.exe"):
        parser.error("Run inside WSL with the Windows Python launcher (py.exe) on PATH.")
    path = subprocess.check_output(["wslpath", "-w", str(Path(__file__).resolve())], text=True).strip()
    try:
        command = ["py.exe", "-3", "-I", path, "--windows-stream", "--port", str(args.port)]
        with LocalRelay(args.port, command) as server:
            print(f"WSL 127.0.0.1:{args.port} -> Windows loopback. Keep open. Ctrl+C stops the relay.", flush=True)
            server.serve_forever()
    except OSError as exc:
        parser.error(f"Cannot listen on WSL port {args.port}: {exc}")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
