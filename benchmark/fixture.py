"""Protocol fixture for isolated integration checks. No external connections."""

import json
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def history_marker(messages):
    # Echo a fingerprint of the actual model context without introducing numeric claims.
    digest = sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()[:12]
    return digest.translate(str.maketrans("0123456789", "ghijklmnop"))


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/embeddings":
            data = {
                "data": [
                    {
                        "index": i,
                        "embedding": [1024] + [byte - 127 for byte in sha256(s.encode()).digest()],
                    }
                    for i, s in enumerate(payload["input"])
                ]
            }
        elif self.path == "/v1/chat/completions":
            request = json.loads(payload["messages"][-1]["content"])
            marker = history_marker(request["conversation_context"])
            first = request["source_excerpts"][0]
            quote = first["text"][:100].strip()
            result = {
                "paragraphs": [
                    {
                        "text": f"Kontext {marker} liegt vor.",
                        "sources": [{"id": first["id"], "quote": quote}],
                    },
                    {
                        "text": "Die Referenznummer ist 99999999999.",
                        "sources": [{"id": first["id"], "quote": quote}],
                    },
                ]
            }
            data = {"choices": [{"message": {"content": json.dumps(result)}}]}
        else:
            self.send_error(404)
            return
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Fixture).serve_forever()
