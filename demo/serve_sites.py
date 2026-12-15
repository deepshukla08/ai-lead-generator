"""Serve the fictional demo websites on this machine.

    python demo/serve_sites.py

Each site gets its own port on 127.0.0.1 and ::1, reachable as
http://<name>.localhost:<port>/ (macOS and Chrome resolve *.localhost to
loopback). The crawler only reads them when FETCH_ALLOW_LOOPBACK=true and
ENVIRONMENT=local.
"""

import functools
import socket
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "sites"
SITES = {
    "relaydesk": 4100,
    "harborsmile": 4101,
    "northsidephysio": 4102,
    "quarryfreight": 4103,
}


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


class V6Server(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def main() -> None:
    servers = []
    for name, port in SITES.items():
        handler = functools.partial(QuietHandler, directory=str(ROOT / name))
        servers.append(ThreadingHTTPServer(("127.0.0.1", port), handler))
        servers.append(V6Server(("::1", port), handler))
        print(f"http://{name}.localhost:{port}/")
    threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in servers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


if __name__ == "__main__":
    main()
