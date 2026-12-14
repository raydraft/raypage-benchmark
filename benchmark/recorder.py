"""Forward Raypage's model calls to the profile's endpoints and record them. Standard library only.

Raypage reaches this service over plain HTTP on an internal network. Each route forwards to one
upstream configured by the stack. Headers other than the content type and Authorization are not
forwarded, and no header is ever recorded.
"""

import http.client
import json
import os
import ssl
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

# The only plain HTTP upstream: the protocol fixture of the offline check.
PLAIN = "http://fixture:8080/v1"
ENDPOINTS = {"chat/completions": "chat", "embeddings": "embeddings"}
TRACE = Path("/trace/calls.jsonl")
TIMEOUT = 300  # Raypage gives up after 120 s; never cut a call shorter than Raypage would.
LOCK = threading.Lock()
SEQUENCE = iter(range(1, 2**62))


def routes(text):
    """Route name -> upstream base URL. Anything unexpected stops the recorder."""
    try:
        table = json.loads(text or "")
    except ValueError:
        table = None
    if not isinstance(table, dict) or not table:
        raise SystemExit("RECORDER_ROUTES must name at least one upstream")
    for name, url in table.items():
        if not isinstance(name, str) or not name.isalnum() or not isinstance(url, str):
            raise SystemExit("Invalid recorder route")
        try:
            parsed = urlsplit(url)
            parsed.port  # noqa: B018 - raises on an invalid port
        except ValueError:
            raise SystemExit("Invalid recorder upstream") from None
        secure = parsed.scheme == "https" and parsed.hostname
        if url != PLAIN and (
            not secure
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or url != url.strip().rstrip("/")
        ):
            raise SystemExit("Recorder upstreams must be HTTPS base URLs")
    return table


ROUTES = {}  # set from the container environment at start


def summary(payload):
    """Embedding inputs without vectors. A single input is the retrieval query."""
    inputs = payload.get("input") if isinstance(payload, dict) else None
    inputs = [inputs] if isinstance(inputs, str) else inputs if isinstance(inputs, list) else []
    texts = [item for item in inputs if isinstance(item, str)]
    result = {"inputs": len(inputs), "characters": sum(map(len, texts))}
    if len(inputs) == 1 and len(texts) == 1:
        result["input"] = texts[0]
    return result


def parsed(body):
    text = body.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


def forward(upstream, endpoint, body, authorization):
    """POST to the configured upstream only. Redirects are returned, never followed."""
    base = urlsplit(upstream)
    if base.scheme == "https":
        connection = http.client.HTTPSConnection(
            base.hostname, base.port, timeout=TIMEOUT, context=ssl.create_default_context()
        )
    else:
        connection = http.client.HTTPConnection(base.hostname, base.port, timeout=TIMEOUT)
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if authorization is not None:
        headers["Authorization"] = authorization
    try:
        connection.request("POST", f"{base.path}/{endpoint}", body=body, headers=headers)
        response = connection.getresponse()
        return response.status, response.getheader("Content-Type"), response.read()
    finally:
        connection.close()


def record(entry):
    line = json.dumps(entry, ensure_ascii=False) + "\n"
    with LOCK, TRACE.open("a", encoding="utf-8") as stream:
        stream.write(line)


class Recorder(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        route, _, endpoint = self.path.removeprefix("/").partition("/")
        kind = ENDPOINTS.get(endpoint)
        if route not in ROUTES or kind is None:
            self.send_error(404)
            return
        try:
            length = int(self.headers["Content-Length"])
        except (TypeError, ValueError):
            self.send_error(411)
            return
        body = self.rfile.read(length)
        with LOCK:
            entry = {"seq": next(SEQUENCE), "time": datetime.now(UTC).isoformat(), "kind": kind}
        entry["route"] = route
        start = monotonic()
        try:
            status, content_type, answer = forward(
                ROUTES[route], endpoint, body, self.headers.get("Authorization")
            )
        except (OSError, ValueError, http.client.HTTPException) as exc:
            status, content_type, answer = 502, None, b""
            entry["error"] = type(exc).__name__
        entry["status"] = status
        entry["seconds"] = round(monotonic() - start, 3)
        if kind == "chat":
            entry["request"] = parsed(body)
            entry["response"] = parsed(answer)
        else:
            request = parsed(body)
            entry["embedding"] = summary(request)
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type or "application/json")
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)
        finally:
            record(entry)


if __name__ == "__main__":
    ROUTES = routes(os.environ.get("RECORDER_ROUTES"))
    ThreadingHTTPServer(("0.0.0.0", 8080), Recorder).serve_forever()
