"""The read-only /dependabot helper must parse real pip-audit / npm audit output correctly."""

import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "dependency_report.py"
spec = importlib.util.spec_from_file_location("dependency_report", SCRIPT)
dr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dr)

PIP_AUDIT = json.dumps({"dependencies": [
    {"name": "pytest", "version": "8.4.2", "vulns": [{"id": "PYSEC-2026-1845", "aliases": [], "fix_versions": ["9.0.3"]}]},
    {"name": "httpx", "version": "0.27.0", "vulns": [{"id": "PYSEC-X", "aliases": [], "fix_versions": []}]},
    {"name": "fastapi", "version": "0.115.0", "vulns": []}]})
NPM_AUDIT = json.dumps({"vulnerabilities": {
    "vite": {"severity": "high", "isDirect": True, "range": "<=6.4.3", "via": ["Path traversal"],
             "fixAvailable": {"name": "vite", "version": "8.3.8", "isSemVerMajor": True}},
    "tinypool": {"severity": "critical", "isDirect": False, "range": "<=2.1.1", "via": [{"title": "RCE gadget"}],
                 "fixAvailable": False}}})


def fake_sh(cmd, cwd=dr.ROOT):
    return (1, PIP_AUDIT if "pip_audit" in " ".join(cmd) else NPM_AUDIT)


def test_report_detects_vulns_and_recommends_without_touching_files(monkeypatch):
    before = {p: p.stat().st_mtime_ns for p in [dr.ROOT / "backend/pyproject.toml", dr.ROOT / "frontend/package.json"]}
    monkeypatch.setattr(dr, "sh", fake_sh)
    rep = dr.build()
    assert rep["clean"] is False
    py = {v["name"]: v for v in rep["python"]["vulnerabilities"]}
    assert py["pytest"]["fix_versions"] == ["9.0.3"] and py["pytest"]["direct"]
    assert py["httpx"]["fix_versions"] == []
    recs = "\n".join(rep["recommendations"])
    assert "pytest 8.4.2" in recs and "9.0.3" in recs and "pixi install" in recs
    assert "no fixed version" in recs                      # httpx: honest about no fix
    assert "upgrade vite to 8.3.8 (BREAKING)" in recs      # major bump flagged
    assert "none available" in recs
    assert recs.index("tinypool") < recs.index("vite")     # critical listed before high
    assert before == {p: p.stat().st_mtime_ns for p in before}  # read-only


def test_compare_logic_reports_fixed_remaining_and_new():
    old = {"python": {"vulnerabilities": [{"name": "pytest", "id": "A"}, {"name": "x", "id": "B"}]},
           "npm": {"vulnerabilities": [{"name": "vite"}]}}
    new = {"python": {"vulnerabilities": [{"name": "x", "id": "B"}, {"name": "y", "id": "C"}]},
           "npm": {"vulnerabilities": []}}
    b, n = dr.vuln_keys(old), dr.vuln_keys(new)
    assert b - n == {"py:pytest:A", "npm:vite"} and b & n == {"py:x:B"} and n - b == {"py:y:C"}


def test_installed_versions_are_compared_against_declared_ranges():
    assert dr.in_python_spec("9.0.3", ">=9.0.3,<10")
    assert not dr.in_python_spec("8.4.2", ">=9.0.3,<10")
    assert dr.norm("Python_Multipart") == "python-multipart"


def test_offline_audit_is_reported_not_treated_as_clean(monkeypatch):
    monkeypatch.setattr(dr, "sh", lambda cmd, cwd=dr.ROOT: (1, "Connection error"))
    rep = dr.build()
    assert rep["python"]["error"] and rep["npm"]["error"] and rep["clean"] is False


def test_duplicate_advisories_from_pip_audit_are_reported_once(monkeypatch):
    dup = json.dumps({"dependencies": [{"name": "pytest", "version": "8.4.2", "vulns": [
        {"id": "PYSEC-1", "aliases": [], "fix_versions": ["9.0.3"]}, {"id": "PYSEC-1", "aliases": [], "fix_versions": ["9.0.3"]}]}]})
    monkeypatch.setattr(dr, "sh", lambda cmd, cwd=dr.ROOT: (1, dup if "pip_audit" in " ".join(cmd) else "{}"))
    assert len(dr.python_section()["vulnerabilities"]) == 1


def test_python_drift_installed_version_outside_declared_range(monkeypatch):
    monkeypatch.setattr(dr, "sh", lambda cmd, cwd=dr.ROOT: (0, json.dumps({"dependencies": []})))
    real = dr.metadata.version
    monkeypatch.setattr(dr.metadata, "version", lambda n: "8.0.0" if n == "pytest" else real(n))
    rows = {r["name"]: r for r in dr.python_section()["packages"]}
    assert rows["pytest"]["status"] == "OUTSIDE DECLARED RANGE" and rows["pytest"]["installed"] == "8.0.0"
    assert rows["fastapi"]["status"] == "ok"


def test_python_drift_missing_package(monkeypatch):
    monkeypatch.setattr(dr, "sh", lambda cmd, cwd=dr.ROOT: (0, json.dumps({"dependencies": []})))
    real = dr.metadata.version

    def fake(n):
        if n == "respx":
            raise dr.metadata.PackageNotFoundError(n)
        return real(n)

    monkeypatch.setattr(dr.metadata, "version", fake)
    assert {r["name"]: r["status"] for r in dr.python_section()["packages"]}["respx"] == "NOT INSTALLED"


def _fake_frontend(tmp_path, installed, locked="1.2.0"):
    fe = tmp_path / "frontend"
    (fe / "node_modules" / "foo").mkdir(parents=True)
    (fe / "package.json").write_text(json.dumps({"dependencies": {"foo": "^1.0.0"}}))
    (fe / "package-lock.json").write_text(json.dumps({"packages": {"node_modules/foo": {"version": locked}}}))
    if installed:
        (fe / "node_modules" / "foo" / "package.json").write_text(json.dumps({"version": installed}))
    return fe


def test_npm_drift_installed_differs_from_lock(tmp_path, monkeypatch):
    _fake_frontend(tmp_path, installed="1.1.0")
    monkeypatch.setattr(dr, "ROOT", tmp_path)
    monkeypatch.setattr(dr, "sh", lambda cmd, cwd=None: (0, json.dumps({"vulnerabilities": {}})))
    row = dr.npm_section()["packages"][0]
    assert (row["locked"], row["installed"]) == ("1.2.0", "1.1.0") and "INSTALLED != LOCKED" in row["status"]


def test_npm_in_sync_and_not_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(dr, "ROOT", tmp_path)
    monkeypatch.setattr(dr, "sh", lambda cmd, cwd=None: (0, json.dumps({"vulnerabilities": {}})))
    _fake_frontend(tmp_path, installed="1.2.0")
    assert dr.npm_section()["packages"][0]["status"] == "ok"
    (tmp_path / "frontend/node_modules/foo/package.json").unlink()
    assert dr.npm_section()["packages"][0]["status"] == "NOT INSTALLED"
