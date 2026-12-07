"""Shared fuzz logic for StudyBuddy's three untrusted-input surfaces. It does NOT import atheris.

    fuzz_parsers.py   bytes -> PDF / PPTX / DOCX parsing and type detection          (backend/app/ingestion/parsers.py)
    fuzz_upload.py    filename + bytes -> the real upload endpoint and its validation (POST /courses/{id}/materials)
    fuzz_api.py       schema-driven JSON bodies, path ids and junk -> every JSON route (the OpenAPI schema is the source)

Two consumers use the functions below:
  * the Atheris (libFuzzer, coverage-guided) targets in this directory, run for a limited time inside an isolated container
    (fuzz/Dockerfile, .github/workflows/fuzz.yml);
  * backend/tests/test_fuzz_harness.py, which replays seed inputs and a deterministic batch of mutations on every CI run, on any OS.

An input that breaks an invariant raises AssertionError (or lets an unexpected exception escape), which libFuzzer reports as a crash.
The invariants are the security properties of the app: bad input is rejected with a clean 4xx; it never causes a 5xx, never leaks a
stack trace or a server path, never lets an uploaded filename choose where a file is written, and never raises anything but the
documented IngestionError from the parsers. Everything runs offline against fakes (no Ollama, no model download, no network).
"""

from __future__ import annotations

import json
import os
import random
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"

MAX_INPUT = 1 << 20          # 1 MiB: larger inputs only slow the fuzzer down
ZIP_LIMIT = 16 * 1024 * 1024  # harness-only cap on what a zip may expand to (the app's own limit is larger)
LEAKS = ("Traceback (most recent call last)", 'File "/', "File \"C:\\", "sqlalchemy.exc", "pydantic_core")


def configure_environment() -> None:
    """Offline, throw-away configuration. Must run before `app` is imported. Existing values (pytest's conftest) win."""
    os.environ.setdefault("STUDYBUDDY_DATA_DIR", tempfile.mkdtemp(prefix="studybuddy-fuzz-"))
    os.environ.setdefault("STUDYBUDDY_DATABASE_URL", "sqlite://")
    os.environ.setdefault("STUDYBUDDY_LLM_PROVIDER", "fake")  # fake LLM and fake transcriber: no network, no model
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))


def quiet_logging() -> None:
    """For the Atheris processes only: parsers log a warning for every malformed file they are fed (tens of thousands per run),
    which would bury a real finding. Findings are reported through exceptions, which logging does not affect."""
    import logging

    logging.disable(logging.CRITICAL)


class ByteReader:
    """Turns a fuzzer input into a stream of decisions. Running out of bytes yields the minimum, so every input is valid."""

    def __init__(self, data: bytes) -> None:
        self.data, self.pos = data, 0

    def byte(self) -> int:
        if self.pos >= len(self.data):
            return 0
        b = self.data[self.pos]
        self.pos += 1
        return b

    def int_in(self, lo: int, hi: int) -> int:
        return lo + self.byte() % (hi - lo + 1) if hi > lo else lo

    def bool(self) -> bool:
        return self.byte() % 2 == 1

    def choice(self, seq):
        return seq[self.int_in(0, len(seq) - 1)]

    def take(self, n: int) -> bytes:
        out = self.data[self.pos:self.pos + n]
        self.pos += len(out)
        return out

    def rest(self) -> bytes:
        out = self.data[self.pos:]
        self.pos = len(self.data)
        return out

    def text(self, max_len: int) -> str:
        return self.take(self.int_in(0, max_len)).decode("utf-8", errors="replace")


def mutate(r: ByteReader, seed: bytes) -> bytes:
    """Structure-preserving mutations of a valid document: this is what gets past the magic bytes into the parsers."""
    b = bytearray(seed)
    for _ in range(r.int_in(0, 8)):
        if not b:
            break
        op, pos = r.int_in(0, 5), r.int_in(0, len(b) - 1)
        if op == 0:
            b[pos] ^= 1 << r.int_in(0, 7)
        elif op == 1:
            b[pos] = r.byte()
        elif op == 2:
            del b[pos:]
        elif op == 3:
            b[pos:pos] = r.take(r.int_in(1, 32))
        elif op == 4:
            del b[pos:pos + r.int_in(1, 64)]
        else:
            b[pos:pos] = b[pos:pos + r.int_in(1, 64)]
    return bytes(b[:MAX_INPUT])


_SEEDS: dict[str, bytes] = {}


def seed_documents() -> dict[str, bytes]:
    """Valid sample documents (generated once, never committed as binaries). A seed that cannot be built here is skipped."""
    if _SEEDS:
        return dict(_SEEDS)
    configure_environment()
    from tests import media_samples, samples  # backend/tests

    makers = {
        "pdf": lambda: samples.sample_pdf(),
        "pdf_blank_page": lambda: samples.sample_pdf(blank=(1,)),
        "pptx": lambda: samples.sample_pptx(),
        "pptx_blank_slide": lambda: samples.sample_pptx(with_blank=True),
        "docx": lambda: samples.sample_docx(),
        "docx_no_headings": lambda: samples.sample_docx(headings=False),
        "pptx_media": lambda: media_samples.pptx_with_media(),
        "docx_image": lambda: media_samples.docx_with_image(),
    }
    out = {}
    for name, make in makers.items():
        try:
            out[name] = make()
        except Exception:  # noqa: BLE001 - a missing optional capability (e.g. video encoding) only shrinks the seed set
            continue
    _SEEDS.update(out)
    return out


KINDS = ("pdf", "pptx", "docx")


def kind_of(seed_name: str) -> str:
    return "pdf" if seed_name.startswith("pdf") else "pptx" if seed_name.startswith("pptx") else "docx"


# --------------------------------------------------------------------------- target 1: document parsing
def check_parse(data: bytes) -> None:
    """First byte picks the document type, the rest is the file. The only allowed failure is the documented IngestionError."""
    if not data:
        return
    configure_environment()
    from app.ingestion import parsers

    kind, body = KINDS[data[0] % 3], data[1:MAX_INPUT]
    try:  # the type detector either names the right type or rejects the file with IngestionError: nothing else
        assert parsers.detect_type(f"x.{kind}", body[:16]) == kind
    except parsers.IngestionError:
        pass
    try:  # the parsers are fuzzed even when the magic bytes are damaged, since they must not depend on the detector
        if kind != "pdf":
            parsers.check_zip_safety(body, kind, ZIP_LIMIT)
        doc = parsers.parse_file(kind, body)
    except parsers.IngestionError:
        return  # rejected cleanly, with a message that is safe to show
    assert doc.file_type == kind and doc.unit_kind in ("page", "slide", "section"), "parser returned a malformed document"
    numbers = [u.unit_no for u in doc.units]
    assert numbers == sorted(set(numbers)) and all(n >= 1 for n in numbers), f"bad unit numbers {numbers[:10]}"
    assert all(isinstance(u.text, str) for u in doc.units) and all(isinstance(w, str) for w in doc.warnings)


def write_parser_corpus(directory: Path, seeds: dict[str, bytes] | None = None) -> int:
    directory.mkdir(parents=True, exist_ok=True)
    seeds = seeds if seeds is not None else seed_documents()
    for name, blob in seeds.items():
        (directory / f"seed-{name}").write_bytes(bytes([KINDS.index(kind_of(name))]) + blob)
    return len(seeds)


# --------------------------------------------------------------------------- shared: a real app behind TestClient
class Session:
    """The real FastAPI app (fake LLM, in-memory database, throw-away data directory) plus a little seeded content."""

    UPLOAD_NAMES = ("notes", "slides", "a", "..", "../../etc/passwd", "C:\\Windows\\win", "x" * 300, "\u202e\u0000é\n", "")
    UPLOAD_EXTS = (".pdf", ".pptx", ".docx", ".PDF", ".docx.", ".exe", ".pdf.exe", "", ".txt", ".zip", "/../.pdf")

    def __init__(self, client) -> None:
        self.client = client
        self.seeds = seed_documents()
        self.seed_names = sorted(self.seeds)
        self.course_id: int | None = None
        self.uploads = 0
        from app.config import get_settings

        self.data_dir = str(get_settings().data_dir)
        self.uploads_dir = get_settings().uploads_dir

    # -- response invariants
    def assert_safe(self, resp, allowed: set[int] | None = None) -> None:
        text = resp.text[:200_000]
        assert resp.status_code < 500, f"{resp.request.method} {resp.request.url.path} -> {resp.status_code}: {text[:300]}"
        if allowed is not None:
            assert resp.status_code in allowed, f"unexpected status {resp.status_code}: {text[:300]}"
        # JSON escapes quotes and backslashes, so look at the raw body and at its unescaped form
        unescaped = text.replace('\\"', '"').replace("\\\\", "\\").replace("\\/", "/")
        for leak in (*LEAKS, self.data_dir, self.data_dir.replace("\\", "/")):
            assert leak not in text and leak not in unescaped, f"response leaks {leak!r}: {text[:300]}"
        if resp.content and "application/json" in resp.headers.get("content-type", ""):
            resp.json()  # a non-empty JSON response must be valid JSON (204 No Content legitimately has no body)

    # -- seeded state
    def ensure_course(self) -> int:
        if self.course_id is not None and self.client.get(f"/api/v1/courses/{self.course_id}").status_code == 200:
            return self.course_id
        self.course_id = self.client.post("/api/v1/courses", json={"name": "Fuzz course"}).json()["id"]
        self.uploads = 0
        return self.course_id

    def seed_content(self) -> None:
        """A course with a parsed material, generated notes/quiz/flashcards and a plan, so routes with ids reach real code."""
        cid = self.ensure_course()
        docx = self.seeds.get("docx")
        if docx:
            self.client.post(f"/api/v1/courses/{cid}/materials", files={"file": ("seed.docx", docx)})
        for kind in ("notes", "quizzes", "flashcards"):
            self.client.post(f"/api/v1/courses/{cid}/{kind}/generate", json={"material_ids": [1]})
        self.client.post(f"/api/v1/courses/{cid}/schedules", json={"exam_date": "2999-01-01", "material_ids": [1]})

    # -- target 2: the upload endpoint
    def upload(self, data: bytes) -> int:
        """Fuzz one upload (see encode_upload_seed for the byte layout). Returns the HTTP status."""
        r = ByteReader(data)
        cid = self.ensure_course()
        if self.uploads >= 60:  # bound memory: start over with a fresh course
            self.client.delete(f"/api/v1/courses/{cid}")
            self.course_id = None
            cid = self.ensure_course()
        if self.seed_names and r.int_in(0, 9) != 0:
            name = self.seed_names[r.int_in(0, len(self.seed_names) - 1)]
            content = mutate(r, self.seeds[name])
            ext = "." + kind_of(name) if r.int_in(0, 5) else r.choice(self.UPLOAD_EXTS)
        else:
            content, ext = r.rest()[:MAX_INPUT], r.choice(self.UPLOAD_EXTS)
        filename = r.choice(self.UPLOAD_NAMES) + ext if r.bool() else r.text(40) + ext
        resp = self.client.post(f"/api/v1/courses/{cid}/materials", files={"file": (filename, content)})
        self.assert_safe(resp, {201, 413, 422})
        if resp.status_code != 201:
            return resp.status_code
        self.uploads += 1
        body = resp.json()
        shown = body["filename"]
        assert "/" not in shown and "\\" not in shown and 0 < len(shown) <= 200, f"unsanitised filename {shown!r}"
        for path in self.uploads_dir.rglob("*"):  # nothing may be written outside <uploads>/<course>/<32 hex>.<kind>
            if path.is_file():
                rel = path.relative_to(self.uploads_dir).as_posix()
                assert re.fullmatch(r"\d+/[0-9a-f]{32}\.(pdf|pptx|docx)", rel), f"unexpected stored file {rel!r}"
        return 201

    # -- target 3: every JSON route
    def api(self, data: bytes) -> None:
        r = ByteReader(data)
        routes = json_routes()
        if not self.client.get("/api/v1/courses").json():
            self.seed_content()
        method, path, schema = routes[r.int_in(0, len(routes) - 1)]
        url = re.sub(r"\{[^}]+\}", lambda _m: str(r.choice(ID_VALUES) if r.int_in(0, 4) else r.int_in(1, 4)), path)
        kwargs: dict = {}
        if method in ("POST", "PUT", "PATCH") and schema is not None:
            if r.int_in(0, 15) == 0:  # not even JSON
                kwargs = {"content": r.take(200), "headers": {"content-type": r.choice(["application/json", "text/plain", ""])}}
            else:
                kwargs = {"content": json.dumps(gen_value(r, schema, components(), 0)), "headers": {"content-type": "application/json"}}
        resp = self.client.request(method, url, **kwargs)
        self.assert_safe(resp)


# --------------------------------------------------------------------------- OpenAPI-driven generation
ID_VALUES = ("0", "-1", "1", "2", "3", "999999999999", "9" * 30, "abc", "1.5", "%00", "..%2f", "null", "")
_SPEC: dict = {}


def spec() -> dict:
    if not _SPEC:
        configure_environment()
        from app.main import app

        _SPEC.update(app.openapi())
    return _SPEC


def components() -> dict:
    return spec().get("components", {}).get("schemas", {})


def json_routes() -> list[tuple[str, str, dict | None]]:
    """(method, path, JSON body schema or None). Multipart uploads have their own target."""
    out = []
    for path, ops in sorted(spec()["paths"].items()):
        for method, op in sorted(ops.items()):
            content = op.get("requestBody", {}).get("content", {})
            if "multipart/form-data" in content:
                continue
            out.append((method.upper(), path, content.get("application/json", {}).get("schema")))
    return out


def junk(r: ByteReader):
    return r.choice([None, True, False, "", "x" * 5000, 0, -1, 2**63, [], {}, [[]], {"a": {"b": []}}, r.text(30), 1.5])


def gen_value(r: ByteReader, schema: dict, comps: dict, depth: int):
    """A value for `schema`, usually of the right type but fuzzed (boundaries, huge strings), sometimes deliberately wrong."""
    if depth > 4 or r.int_in(0, 9) == 0:
        return junk(r)
    if "$ref" in schema:
        return gen_value(r, comps[schema["$ref"].split("/")[-1]], comps, depth + 1)
    for key in ("anyOf", "oneOf", "allOf"):
        if key in schema:
            return gen_value(r, r.choice(schema[key]), comps, depth + 1)
    if "enum" in schema:
        return r.choice(schema["enum"]) if r.int_in(0, 3) else junk(r)
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        required = set(schema.get("required", []))
        out = {k: gen_value(r, sub, comps, depth + 1) for k, sub in schema.get("properties", {}).items() if k in required or r.bool()}
        if r.int_in(0, 7) == 0:
            out[r.text(8)] = junk(r)  # unexpected extra field
        return out
    if kind == "array":
        return [gen_value(r, schema.get("items", {}), comps, depth + 1) for _ in range(r.int_in(0, 5))]
    if kind == "string":
        if schema.get("format") == "date" and r.bool():
            return r.choice(["2999-01-01", "1970-01-01", "2026-02-30", "0000-00-00", "9999-12-31", "not a date"])
        return r.text(r.choice([0, 1, 5, 50, 300, 3000]))
    if kind == "integer":
        return r.choice([0, 1, -1, 2, 5, 10, 100, 2**31, 2**63, -(2**63), r.int_in(0, 1000)])
    if kind == "number":
        return r.choice([0.0, -1.5, 1e308, 3.14, r.int_in(0, 1000)])
    if kind == "boolean":
        return r.bool()
    return junk(r)


def encode_upload_seed(seed_index: int) -> bytes:
    """Fuzzer input that makes Session.upload send seed document #seed_index UNMODIFIED, with a matching filename.

    Byte layout, in the order Session.upload consumes it (keep the two together):
      1 -> use a seed document (not raw bytes); seed_index -> which one; 0 -> no mutations; 1 -> use the seed's own extension;
      1 -> take the filename from the fixed list; 0 -> its first entry ("notes").
    """
    return bytes([1, seed_index, 0, 1, 1, 0])


# --------------------------------------------------------------------------- the real app, created on first use
_SESSION: Session | None = None


def default_session() -> Session:
    """A long-lived session for the Atheris processes (pytest passes its own client to Session instead)."""
    global _SESSION
    if _SESSION is None:
        configure_environment()
        from fastapi.testclient import TestClient

        from app.main import app

        # A server error must come back as a 500 to assert on. The Host is "localhost": the API refuses any other.
        client = TestClient(app, base_url="http://localhost", raise_server_exceptions=False)
        client.__enter__()  # runs the lifespan: migrations on the fresh database
        _SESSION = Session(client)
    return _SESSION


def check_upload(data: bytes) -> None:
    default_session().upload(data[:MAX_INPUT])


def check_api(data: bytes) -> None:
    default_session().api(data[:MAX_INPUT])


def deterministic_inputs(seed: int, count: int, max_len: int = 400) -> list[bytes]:
    """Reproducible pseudo-random fuzzer inputs for the regular test suite."""
    rng = random.Random(seed)
    return [bytes(rng.randrange(256) for _ in range(rng.randrange(0, max_len))) for _ in range(count)]
