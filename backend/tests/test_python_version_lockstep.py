"""The runtime image, the fuzz image and the Pixi environment must run the same Python.

docker/runtime-requirements.txt is generated from pixi.lock for ONE Python (cp312 wheels, hash-pinned). A different interpreter in either
image makes `pip install --require-hashes` fail on a hash mismatch (what happens to Dependabot's python:3.15-slim PRs), and a bump of
only one of the two images would leave them on different Pythons. Dependabot opens separate PRs for the two Dockerfiles, so this test
makes that mismatch a failing check instead of a silent drift.
"""
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def python_base(dockerfile: str) -> str:
    text = (ROOT / dockerfile).read_text(encoding="utf-8")
    refs = re.findall(r"^FROM\s+(python:\S+)", text, re.M)
    assert len(refs) == 1, f"{dockerfile}: expected exactly one python base image, found {refs}"
    return refs[0]


def minor(ref: str) -> str:
    m = re.match(r"python:(\d+\.\d+)", ref)
    assert m, ref
    return m.group(1)


def test_runtime_and_fuzz_images_use_the_identical_python_base():
    runtime, fuzz = python_base("Dockerfile"), python_base("fuzz/Dockerfile")
    assert runtime == fuzz, f"Dockerfile uses {runtime} but fuzz/Dockerfile uses {fuzz}: bump both together"


def test_python_base_is_pinned_by_digest():
    for f in ("Dockerfile", "fuzz/Dockerfile"):
        assert re.search(r"@sha256:[0-9a-f]{64}$", python_base(f)), f"{f}: the python base image must be pinned by digest"


def test_images_match_the_pixi_python():
    pixi = tomllib.loads((ROOT / "pixi.toml").read_text(encoding="utf-8"))["dependencies"]["python"]
    pixi_minor = ".".join(pixi.split(".")[:2])
    assert minor(python_base("Dockerfile")) == pixi_minor, f"images run Python {minor(python_base('Dockerfile'))}, Pixi pins {pixi}"


def test_hash_pinned_requirements_were_generated_for_that_python():
    header = (ROOT / "docker" / "runtime-requirements.txt").read_text(encoding="utf-8").splitlines()[:6]
    assert any(f"Python {minor(python_base('Dockerfile'))}" in line for line in header), (
        "docker/runtime-requirements.txt was generated for a different Python: run `pixi run export-requirements`")


def test_project_supports_the_image_python():
    py = tomllib.loads((ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8"))["project"]["requires-python"]
    floor = re.search(r">=\s*(\d+\.\d+)", py)
    assert floor and tuple(map(int, floor.group(1).split("."))) <= tuple(map(int, minor(python_base("Dockerfile")).split("."))), py
