"""docker/runtime-requirements.txt is a generated, hash-pinned view of pixi.lock (see scripts/export_requirements.py)."""
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("export_requirements", ROOT / "scripts" / "export_requirements.py")
exp = importlib.util.module_from_spec(spec)
sys.modules["export_requirements"] = exp
spec.loader.exec_module(exp)

TEXT = exp.render()
PINS = dict(re.findall(r"^([A-Za-z0-9_.\-]+)==(\S+) \\$", TEXT, re.M))
HASHES = re.findall(r"^    --hash=sha256:([0-9a-f]+)$", TEXT, re.M)


def test_committed_file_matches_pixi_lock():
    committed = (ROOT / "docker" / "runtime-requirements.txt").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert committed == TEXT, "run `pixi run export-requirements` and commit docker/runtime-requirements.txt"


def test_every_package_is_pinned_exactly_with_one_sha256():
    assert len(PINS) >= 40
    assert len(HASHES) == len(PINS)
    assert all(len(h) == 64 for h in HASHES)
    # no unpinned or ranged lines, no URLs, no editable installs
    body = [ln for ln in TEXT.splitlines() if ln and not ln.startswith("#")]
    assert all(re.fullmatch(r"[A-Za-z0-9_.\-]+==\S+ \\|    --hash=sha256:[0-9a-f]{64}", ln) for ln in body)


@pytest.mark.parametrize("dev_only", ["pytest", "pytest-cov", "respx", "ruff", "pip-audit", "bandit", "coverage"])
def test_dev_tools_are_not_in_the_runtime_image(dev_only):
    assert dev_only not in {n.lower() for n in PINS}


@pytest.mark.parametrize("needed", [
    "fastapi", "uvicorn", "sqlalchemy", "alembic", "pypdf", "python-pptx", "python-docx", "pillow", "faster-whisper", "av",
    "python-multipart", "pydantic-settings", "httpx",
])
def test_runtime_dependencies_are_present(needed):
    assert needed in {n.lower() for n in PINS}


def test_extras_and_platform_markers_are_applied_for_linux():
    names = {n.lower() for n in PINS}
    assert "uvicorn" in names and "httptools" in names and "watchfiles" in names  # uvicorn[standard] extra
    assert "uvloop" in names                  # sys_platform != "win32" marker: included for Linux
    assert "colorama" not in names            # sys_platform == "win32" marker: excluded for Linux


def test_the_project_itself_is_not_listed():
    assert "studybuddy-backend" not in {n.lower() for n in PINS}


def test_header_says_generated():
    assert TEXT.startswith("# GENERATED from pixi.lock")
