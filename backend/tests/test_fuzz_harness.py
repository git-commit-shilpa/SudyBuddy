"""Regular-CI side of fuzzing: replay seeds and a deterministic batch of mutations through the SAME harness the Atheris targets use.

The coverage-guided fuzzers (fuzz/fuzz_*.py) run time-boxed in an isolated container (.github/workflows/fuzz.yml). These tests make
sure the harness itself works, that its invariants are not vacuous, and that previously found problems stay fixed, on every PR and OS.
"""
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

FUZZ = Path(__file__).resolve().parents[2] / "fuzz"
sys.path.insert(0, str(FUZZ))
import harness  # noqa: E402

SEEDS = harness.seed_documents()


@pytest.fixture
def session(client):
    return harness.Session(client)


def test_seed_documents_cover_every_format():
    kinds = {harness.kind_of(n) for n in SEEDS}
    assert kinds == {"pdf", "pptx", "docx"} and len(SEEDS) >= 5


@pytest.mark.parametrize("name", sorted(SEEDS))
def test_valid_seeds_parse_and_upload_cleanly(name, session):
    harness.check_parse(bytes([harness.KINDS.index(harness.kind_of(name))]) + SEEDS[name])
    resp = session.client.post(
        f"/api/v1/courses/{session.ensure_course()}/materials", files={"file": (f"seed.{harness.kind_of(name)}", SEEDS[name])})
    session.assert_safe(resp, {201})


def test_encoded_upload_seeds_upload_the_document_unmodified(session):
    """The corpus the container starts from (fuzz/run_fuzzers.py) must really exercise the success path of the upload endpoint."""
    for index, name in enumerate(sorted(SEEDS)):
        assert session.upload(harness.encode_upload_seed(index)) == 201, f"seed {name} was not accepted"


def test_runner_builds_all_three_corpora(tmp_path):
    sys.path.insert(0, str(FUZZ))
    import run_fuzzers

    run_fuzzers.seed_corpora(tmp_path)
    for target in run_fuzzers.TARGETS:
        assert any((tmp_path / target).iterdir()), target
    parser_seeds = list((tmp_path / "parsers").iterdir())
    assert len(parser_seeds) == len(SEEDS)
    for f in parser_seeds:  # first byte selects the document type, the rest is a valid document that parses
        harness.check_parse(f.read_bytes())


def _run(script: str, budget: int, capsys):
    sys.path.insert(0, str(FUZZ))
    import run_fuzzers

    rc = run_fuzzers.run_target([sys.executable, "-c", script], budget)
    return rc, capsys.readouterr().out


def test_runner_hides_only_the_per_edge_noise_and_keeps_crash_output(capsys):
    script = (
        "import sys\n"
        "print('#5\\tNEW    cov: 10 ft: 12'); print('#6\\tREDUCE cov: 10 ft: 12'); print('#8\\tpulse  cov: 10')\n"
        "print('Traceback (most recent call last):'); print('AssertionError: parser returned a malformed document')\n"
        "sys.exit(77)"
    )
    rc, out = _run(script, 30, capsys)
    assert rc == 77, "the fuzzer's exit code must be propagated so a crash fails the run"
    assert "NEW" not in out and "REDUCE" not in out and "2 'new coverage' lines not shown" in out
    assert "pulse" in out and "Traceback" in out and "AssertionError: parser returned a malformed document" in out


def test_runner_kills_a_fuzzer_that_ignores_its_time_budget(capsys):
    script = "import time\nwhile True:\n    print('still running', flush=True); time.sleep(0.05)"
    rc, out = _run(script, 1, capsys)
    assert rc == 124 and "hard time limit" in out


def _mutated(count: int, seed: int):
    rng = random.Random(seed)
    names = sorted(SEEDS)
    for _ in range(count):
        name = names[rng.randrange(len(names))]
        reader = harness.ByteReader(bytes(rng.randrange(256) for _ in range(64)))
        yield bytes([harness.KINDS.index(harness.kind_of(name))]) + harness.mutate(reader, SEEDS[name])


def test_parsers_survive_mutated_documents():
    for data in _mutated(250, seed=1):
        harness.check_parse(data)


def test_parsers_survive_random_bytes():
    for data in harness.deterministic_inputs(seed=2, count=300, max_len=2000):
        harness.check_parse(data)


def test_upload_endpoint_survives_fuzzed_files_and_names(session):
    for data in harness.deterministic_inputs(seed=3, count=60, max_len=300):
        session.upload(data)


def test_api_survives_fuzzed_json_bodies_and_ids(session):
    for data in harness.deterministic_inputs(seed=4, count=250, max_len=400):
        session.api(data)


def test_api_routes_are_discovered_from_the_openapi_schema():
    routes = harness.json_routes()
    assert len(routes) >= 30
    pairs = {(m, p) for m, p, _s in routes}
    assert ("POST", "/api/v1/courses") in pairs and ("PATCH", "/api/v1/courses/{cid}") in pairs
    assert ("POST", "/api/v1/courses/{cid}/materials") not in pairs  # multipart: covered by the upload target
    assert any(schema is not None for _m, _p, schema in routes)


# --------------------------------------------------------------------------- the invariants must actually bite
def fake_response(status=200, body=None, method="GET", path="/x"):
    text = json.dumps({} if body is None else body)
    return SimpleNamespace(
        status_code=status, text=text, content=text.encode(), headers={"content-type": "application/json"}, json=lambda: json.loads(text),
        request=SimpleNamespace(method=method, url=SimpleNamespace(path=path)))


def test_a_server_error_is_a_finding(session):
    with pytest.raises(AssertionError, match="500"):
        session.assert_safe(fake_response(500, {"detail": "boom"}))


@pytest.mark.parametrize("leak", [
    'Traceback (most recent call last):\n  File "/srv/app.py", line 3', 'File "/usr/lib/x.py"', "sqlalchemy.exc.OperationalError"])
def test_a_stack_trace_is_a_finding(session, leak):
    with pytest.raises(AssertionError, match="leaks"):
        session.assert_safe(fake_response(422, {"detail": leak}))


def test_a_leaked_server_path_is_a_finding(session):
    with pytest.raises(AssertionError, match="leaks"):
        session.assert_safe(fake_response(422, {"detail": "no such file " + session.data_dir}))


def test_an_unexpected_status_is_a_finding(session):
    with pytest.raises(AssertionError, match="unexpected status"):
        session.assert_safe(fake_response(200), {201, 422})


def test_a_clean_rejection_is_not_a_finding(session):
    session.assert_safe(fake_response(422, {"detail": "The file is empty."}), {201, 413, 422})


def test_parser_invariant_rejects_anything_but_ingestion_error(monkeypatch):
    from app.ingestion import parsers

    def boom(kind, data):
        raise RuntimeError("an unexpected parser crash")

    monkeypatch.setattr(parsers, "parse_file", boom)
    with pytest.raises(RuntimeError):
        harness.check_parse(b"\x00%PDF-1.4 anything")


def test_byte_reader_never_runs_out_and_mutation_is_bounded():
    r = harness.ByteReader(b"")
    assert r.byte() == 0 and r.int_in(5, 9) == 5 and r.text(10) == "" and r.rest() == b""
    big = bytes(range(256)) * 8
    assert len(harness.mutate(harness.ByteReader(bytes(range(200))), big)) <= harness.MAX_INPUT
