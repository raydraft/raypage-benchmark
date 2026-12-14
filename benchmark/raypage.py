"""Raypage HTTP adapter. Runs inside the isolated client container."""

import json
import secrets
import sys
from datetime import UTC, datetime
from http.cookiejar import CookieJar
from pathlib import Path
from time import monotonic
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

ORIGIN = "http://raypage:8000"
ROOT = Path("/input")


def progress(phase, completed, total, started, *, status=""):
    elapsed = max(0, monotonic() - started)
    remaining = ""
    if 0 < completed < total:
        minutes, seconds = divmod(round(elapsed * (total - completed) / completed), 60)
        remaining = f" | ~{minutes}:{seconds:02d} left in phase"
    print(
        f"{phase} {completed}/{total} | {elapsed:.0f}s elapsed{remaining}{status}",
        file=sys.stderr,
        flush=True,
    )


def session():
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
    client.addheaders = [("Origin", ORIGIN)]
    return client


def request(client, method, path, *, payload=None, upload=None):
    req = Request(f"{ORIGIN}/api/{path}", method=method)
    if upload:
        boundary = secrets.token_hex(24)
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        header = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{upload}.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n"
        )
        req.data = (
            header.encode()
            + (ROOT / "archive" / f"{upload}.pdf").read_bytes()
            + f"\r\n--{boundary}--\r\n".encode()
        )
    elif payload is not None:
        req.add_header("Content-Type", "application/json")
        req.data = json.dumps(payload).encode()
    try:
        with client.open(req, timeout=300) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"{path.split('/')[0]} returned HTTP {exc.code}") from None


def setup(owner, member):
    if not request(owner, "GET", "auth/status")["setup_required"]:
        raise RuntimeError("Expected an uninitialized instance")
    request(
        owner,
        "POST",
        "auth/setup",
        payload={"email": "owner@example.invalid", "password": secrets.token_urlsafe()},
    )
    (workspace,) = request(owner, "GET", "workspaces")
    wid = workspace["id"]
    for client in (owner, member):
        client.addheaders.append(("X-Workspace-ID", wid))
    if request(owner, "GET", "documents"):
        raise RuntimeError("Archive is not empty")
    invite = request(
        owner,
        "POST",
        f"workspaces/{wid}/invites",
        payload={"email": "member@example.invalid", "role": "member", "send_email": False},
    )
    accepted = request(
        member,
        "POST",
        "invites/accept",
        payload={"token": invite["token"], "password": secrets.token_urlsafe()},
    )
    if accepted["workspace_id"] != wid:
        raise RuntimeError("Unexpected workspace")


def ingest(owner, documents):
    identities = {}
    pages = {}
    imports = []
    started = monotonic()
    progress("Import", 0, len(documents), started)
    for i, item in enumerate(documents, 1):
        name = item["id"]
        start = monotonic()
        result = request(owner, "POST", "documents", upload=name)
        doc = result["document"]
        version = result["version"]
        if (
            version["index_status"] not in ("ready", "indexed")
            or doc["capture_pending"]
            or version["page_count"] != item["pages"]
        ):
            raise RuntimeError(f"Import incomplete for {name} ({version['index_status']})")
        imports.append(
            {
                "id": name,
                "seconds": monotonic() - start,
                "warning": result.get("warning"),
                "index_status": version["index_status"],
            }
        )
        vid = version["id"]
        identities[doc["id"], vid] = name
        for n in range(1, item["pages"] + 1):
            page = request(owner, "GET", f"versions/{vid}/pages/{n}")
            pages[f"{name}:{n}"] = [block["text"] for block in page["blocks"]]
        progress("Import", i, len(documents), started)
    docs = request(owner, "GET", "documents")
    ready = {
        (doc["id"], doc["latest_version"]["id"])
        for doc in docs
        if not doc["capture_pending"]
        and doc["latest_version"]["index_status"] in ("ready", "indexed")
    }
    if ready != set(identities) or len(ready) != len(documents):
        raise RuntimeError("Archive changed during import")
    return identities, pages, imports


def ask(client, turn, history, identities):
    question = turn["question"]
    raw = request(
        client,
        "POST",
        "chat",
        payload={
            "question": question,
            "save_chat": False,
            "include_history": False,
            "history": history,
        },
    )
    citations = []
    sources = []
    for ref in raw["citations"]:
        key = (ref["document_id"], ref["version_id"])
        citations.append(
            {
                "document": identities.get(key),
                "page": ref["page"],
                "quote": ref["quote"],
                "id": ref["id"],
            }
        )
        sources.append(ref["document_id"])
    answer = raw["answer"]
    # Mirror the temporary chat in the web client, including its six-message window.
    history = history[-4:] + [
        {"role": "user", "content": question},
        {
            "role": "assistant",
            "content": answer[:16000],
            "source_document_ids": list(dict.fromkeys(sources))[:20],
        },
    ]
    return {
        "answer": answer,
        "citations": citations,
        "warnings": raw["warnings"],
        "usage": raw.get("chat_usage"),
    }, history


def run(passes=1):
    manifest = json.loads((ROOT / "manifest.json").read_text())
    owner, member = session(), session()
    health = request(owner, "GET", "health")
    expected = json.loads(Path("/input/profile.json").read_text())
    reported = {k: health.get(k) for k in ("provider", "chat_model", "embedding_model", "version")}
    if (
        not health["worker_ready"]
        or not health["configured"]
        or any(health.get(k) != v for k, v in expected.items())
        or not all(isinstance(v, str) and v for v in reported.values())
    ):
        raise RuntimeError("Unexpected Raypage configuration")
    setup(owner, member)
    identities, pages, imports = ingest(owner, manifest["documents"])
    accounts = {"owner": owner, "member": member}
    results = []
    for n in range(1, passes + 1):
        # Every pass starts each conversation afresh; chats are never saved server-side.
        started = datetime.now(UTC).isoformat()
        phase = "Questions" if passes == 1 else f"Questions (pass {n}/{passes})"
        observations = ask_all(manifest["turns"], accounts, identities, phase)
        results.append({"started": started, "observations": observations})
    print(json.dumps({"profile": reported, "imports": imports, "pages": pages, "passes": results}))


def ask_all(turns, accounts, identities, phase="Questions"):
    history = []
    previous = None
    observations = []
    started = monotonic()
    total = len(turns)
    progress(phase, 0, total, started)
    for i, turn in enumerate(turns, 1):
        start = monotonic()
        conversation = (turn["account"], turn.get("dialogue"))
        if not turn["follow_up"] or conversation != previous:
            history = []
        previous = conversation
        if turn["follow_up"] and not history:
            row = {"error": "previous_turn_failed"}
        else:
            try:
                row, history = ask(
                    accounts[turn["account"]],
                    turn,
                    history,
                    identities,
                )
            except (RuntimeError, OSError) as exc:
                row = {"error": str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__}
                history = []
        observations.append(dict(id=turn["id"], seconds=monotonic() - start, **row))
        if row.get("error"):
            status = "skipped" if row["error"] == "previous_turn_failed" else "error"
        else:
            status = f"citations {len(row['citations'])}, warnings {len(row['warnings'])}"
        progress(phase, i, total, started, status=f" | {turn['id']}  {status}")
    return observations


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
