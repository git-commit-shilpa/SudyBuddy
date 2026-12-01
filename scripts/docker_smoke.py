"""Smoke test for the built Docker image. Run INSIDE the running container (CI copies it to /tmp and `docker exec`s it):

    docker exec <container> python /tmp/docker_smoke.py [path-to-audio-file]

Uses only the Python standard library plus what the image already ships (python-docx, faster-whisper's decoder), so it
doubles as proof that the runtime image has everything the app needs now that pip has been removed from it.
Exits non-zero with a clear message on the first failed check. It never calls an LLM (none is reachable in CI).
"""

from __future__ import annotations

import io
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:8000"
API = BASE + "/api/v1"
MARKER = "Photosynthesis happens in the thylakoid membrane"


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


def call(method: str, url: str, body: bytes | None = None, headers: dict | None = None):
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})  # noqa: S310 (loopback http)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def get_json(path: str):
    status, _, data = call("GET", API + path)
    if status != 200:
        fail(f"GET {path} -> HTTP {status}")
    return json.loads(data)


def post_json(path: str, obj: dict):
    status, _, data = call("POST", API + path, json.dumps(obj).encode(), {"Content-Type": "application/json"})
    return status, json.loads(data) if data else None


def docx_bytes() -> bytes:
    import docx  # shipped in the image (python-docx)

    d = docx.Document()
    d.add_heading("Smoke notes", 1)
    d.add_paragraph(MARKER + ", and the Calvin cycle happens in the stroma.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def upload(course_id: int, name: str, data: bytes):
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    return call("POST", f"{API}/courses/{course_id}/materials", body,
                {"Content-Type": f"multipart/form-data; boundary={boundary}"})


def main() -> None:
    # 1. server + built UI
    status, headers, body = call("GET", API + "/health")
    if status != 200 or json.loads(body) != {"status": "ok"}:
        fail(f"health -> {status} {body[:100]!r}")
    status, headers, body = call("GET", BASE + "/")
    if status != 200 or b'id="root"' not in body:
        fail("the built web UI is not served at /")
    if "default-src 'self'" not in headers.get("content-security-policy", ""):
        fail("Content-Security-Policy header missing")
    print("ok: health, web UI and CSP header")

    # 2. database + migrations: create and list a course
    status, course = post_json("/courses", {"name": "Docker smoke"})
    if status != 201:
        fail(f"create course -> {status}")
    if course["id"] not in [c["id"] for c in get_json("/courses")]:
        fail("created course not listed")
    print("ok: database (create + list course)")

    # 3. ingestion path: upload a DOCX, wait until it is parsed, read the text back
    status, _, data = upload(course["id"], "notes.docx", docx_bytes())
    if status != 201:
        fail(f"upload docx -> {status} {data[:200]!r}")
    mid = json.loads(data)["id"]
    for _ in range(40):
        mat = next(m for m in get_json(f"/courses/{course['id']}/materials") if m["id"] == mid)
        if mat["status"] in ("ready", "failed"):
            break
        time.sleep(1)
    if mat["status"] != "ready":
        fail(f"material did not become ready: {mat['status']} {mat.get('error')}")
    units = get_json(f"/materials/{mid}/units")["units"]
    if not any(MARKER in u["text"] for u in units):
        fail("uploaded text was not extracted")
    print("ok: upload and parse (DOCX)")

    # 4. a corrupt upload is rejected cleanly (no stack trace in the response)
    status, _, data = upload(course["id"], "bad.pdf", b"%PDF-1.4 not really a pdf")
    if status != 422 or b"Traceback" in data:
        fail(f"corrupt upload -> {status} {data[:200]!r}")
    print("ok: corrupt file rejected with a clean 422")

    # 5. AI status with no Ollama reachable: fixed message, no internals (CodeQL py/stack-trace-exposure regression)
    st = get_json("/ai/status")
    if st["available"] is not False or not st["message"].startswith("Cannot reach Ollama"):
        fail(f"unexpected ai/status: {st}")
    for leak in ("Traceback", "http://", "ConnectError", "Errno"):
        if leak in json.dumps(st):
            fail(f"ai/status leaks {leak!r}")
    print("ok: ai/status without Ollama returns the fixed message")

    # 6. every runtime library imports, and the audio decoder (PyAV) works, with pip absent from the image
    import faster_whisper  # noqa: F401
    import numpy  # noqa: F401
    import pptx  # noqa: F401
    import pypdf  # noqa: F401
    from faster_whisper.audio import decode_audio

    if len(sys.argv) > 1:
        samples = decode_audio(sys.argv[1], sampling_rate=16000)
        if not 2.5 <= len(samples) / 16000 <= 5.5:
            fail(f"audio decode returned {len(samples) / 16000:.1f} s")
        print("ok: PyAV decodes the audio fixture")
    print("all smoke checks passed")


if __name__ == "__main__":
    main()
