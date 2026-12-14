"""Restrict a live Raypage instance to the configured HTTPS host."""

import select
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "inference.hetzner.com"


class Tunnel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_CONNECT(self):
        if self.path != f"{HOST}:443":
            self.send_error(403)
            return
        with socket.create_connection((HOST, 443), timeout=15) as upstream:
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
