"""Restrict a live Raypage instance to the profile's HTTPS endpoints. Standard library only."""

import os
import select
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Comma-separated host:port CONNECT targets, set by the stack from the model profile.
ALLOW = frozenset(filter(None, os.environ.get("PROXY_ALLOW", "").split(",")))


def target(path, allow):
    """Return (host, port) for an allowlisted CONNECT target, otherwise None."""
    if path not in allow:
        return None
    host, _, port = path.rpartition(":")
    return host.removeprefix("[").removesuffix("]"), int(port)


class Tunnel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_CONNECT(self):
        destination = target(self.path, ALLOW)
        if destination is None:
            self.send_error(403)
            return
        with socket.create_connection(destination, timeout=15) as upstream:
            self.send_response_only(200, "Connection Established")
            self.end_headers()
            peers = {upstream: self.connection, self.connection: upstream}
            while readable := select.select(list(peers), [], [], 310)[0]:
                for source in readable:
                    block = source.recv(65536)
                    if not block:
                        return
                    peers[source].sendall(block)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Tunnel).serve_forever()
