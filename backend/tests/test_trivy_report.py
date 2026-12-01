"""The weekly report-only Trivy scan: parsing, privacy (counts only) and its security-dashboard integration."""
import importlib.util
import io
import json
import sys
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name):
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


trivy_report = _load("trivy_report")
dash = _load("security_dashboard")

SECRET_BITS = ("CVE-2026-0001", "libsecretpkg", "usr/local/lib/secretpath")


def vuln(sev, fixed=None, status="affected"):
    v = {"VulnerabilityID": "CVE-2026-0001", "PkgName": "libsecretpkg", "Severity": sev, "Status": status}
    if fixed:
        v["FixedVersion"] = fixed
    return v


REPORT = {
    "SchemaVersion": 2,
    "CreatedAt": "2026-11-30T05:00:00Z",
    "Results": [
        {"Target": "img (debian 13.8)", "Class": "os-pkgs", "Vulnerabilities": [
            vuln("HIGH"), vuln("HIGH", status="fix_deferred"), vuln("HIGH", fixed="1.2"), vuln("CRITICAL"), vuln("MEDIUM"),
            vuln("LOW", fixed="2"), vuln("weird")]},
        {"Target": "usr/local/lib/secretpath/pip.dist-info", "Class": "lang-pkgs", "Vulnerabilities": [vuln("MEDIUM", fixed="26")]},
        {"Target": "clean", "Class": "lang-pkgs"},  # Trivy omits the key when there is nothing to report
    ],
}


def test_summarize_counts_by_severity_and_fix_state():
    s = trivy_report.summarize(REPORT)
    assert s["total"] == {"HIGH": 3, "CRITICAL": 1, "MEDIUM": 2, "LOW": 1, "UNKNOWN": 1}  # "weird" -> UNKNOWN
    assert s["unfixed"] == {"HIGH": 2, "CRITICAL": 1, "MEDIUM": 1, "UNKNOWN": 1}
    assert s["fixable"] == {"HIGH": 1, "LOW": 1, "MEDIUM": 1}
    assert s["by_class"] == {"os-pkgs": 7, "lang-pkgs": 1}
    assert s["created"] == "2026-11-30T05:00:00Z"


def test_gate_counts_only_fixable_high_and_critical():
    # exactly what image-scan (ignore-unfixed) fails on: HIGH/CRITICAL that have a fix
    assert trivy_report.gate_would_fail(trivy_report.summarize(REPORT)) == 1


def test_clean_image_is_zero_not_an_error():
    s = trivy_report.summarize({"SchemaVersion": 2, "Results": [{"Target": "x", "Class": "os-pkgs"}]})
    assert sum(s["total"].values()) == 0 and trivy_report.gate_would_fail(s) == 0
    assert trivy_report.summarize({"SchemaVersion": 2})["total"] == {}


@pytest.mark.parametrize("bad", [[], "x", {"foo": 1}, None])
def test_rejects_things_that_are_not_trivy_reports(bad):
    with pytest.raises(ValueError):
        trivy_report.summarize(bad)


def test_output_is_counts_only():
    s = trivy_report.summarize(REPORT)
    for text in (trivy_report.to_markdown(s), trivy_report.to_markdown(s, heading=False), trivy_report.one_line(s)):
        for bit in SECRET_BITS:
            assert bit not in text
    md = trivy_report.to_markdown(s)
    assert md.startswith("## Trivy weekly report") and "| High | 3 | 1 | 2 |" in md
    assert not trivy_report.to_markdown(s, heading=False).startswith("##")
    assert "3 of 4 high/critical have no fix yet" in trivy_report.one_line(s)


# --------------------------------------------------------------------------- dashboard integration
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


class FakeGH:
    """Just enough of the GitHub client: canned JSON for GETs, canned bytes for the artifact download."""

    def __init__(self, runs=None, artifacts=None, zip_bytes=None, run_reason=None):
        self.runs, self.artifacts, self.zip_bytes, self.run_reason = runs, artifacts, zip_bytes, run_reason

    def get(self, path, token=None, paged=False):
        if "/runs?" in path:
            if self.run_reason:
                return dash.unavailable(self.run_reason)
            return dash.Result(True, {"workflow_runs": self.runs or []})
        if path.endswith("/artifacts"):
            return dash.Result(True, {"artifacts": self.artifacts or []})
        raise AssertionError(path)

    def download_zip(self, path):
        return dash.Result(True, self.zip_bytes) if self.zip_bytes is not None else dash.unavailable("download failed")


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for k, v in files.items():
            zf.writestr(k, v)
    return buf.getvalue()


def run(conclusion="success", age_days=2):
    when = (NOW - timedelta(days=age_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"id": 7, "conclusion": conclusion, "updated_at": when, "html_url": "https://example.test/run/7"}


GOOD_ZIP = make_zip({"trivy-weekly.json": json.dumps(REPORT)})
ART = [{"id": 3, "name": "trivy-weekly-report"}]


def test_dashboard_reads_counts_from_the_artifact():
    r = dash.trivy_status(FakeGH([run()], ART, GOOD_ZIP), "o/r", "main", NOW)
    assert r.ok and r.value["conclusion"] == "success" and not r.value["stale"]
    assert r.value["summary"].ok and r.value["summary"].value["total"]["HIGH"] == 3


def test_no_run_yet_is_unavailable_never_zero():
    r = dash.trivy_status(FakeGH([]), "o/r", "main", NOW)
    assert not r.ok and "no completed runs" in r.reason


def test_api_failure_is_unavailable():
    assert not dash.trivy_status(FakeGH(run_reason="HTTP 403 from GitHub API"), "o/r", "main", NOW).ok


def test_failed_run_has_no_counts():
    r = dash.trivy_status(FakeGH([run("failure")], ART, GOOD_ZIP), "o/r", "main", NOW)
    assert r.ok and r.value["conclusion"] == "failure" and r.value["summary"] is None


@pytest.mark.parametrize("artifacts,zip_bytes", [
    ([], GOOD_ZIP),                                                   # artifact missing
    ([{"id": 3, "name": "trivy-weekly-report", "expired": True}], GOOD_ZIP),  # expired
    (ART, None),                                                      # download failed
    (ART, b"not a zip"),                                              # corrupt
    (ART, make_zip({"other.json": "{}"})),                            # wrong contents
    (ART, make_zip({"trivy-weekly.json": "{not json"})),              # bad JSON
    (ART, make_zip({"trivy-weekly.json": '{"foo": 1}'})),             # not a Trivy report
])
def test_unreadable_artifact_is_unavailable_not_zero(artifacts, zip_bytes):
    r = dash.trivy_status(FakeGH([run()], artifacts, zip_bytes), "o/r", "main", NOW)
    assert r.ok and r.value["summary"] is not None and not r.value["summary"].ok


def test_old_scan_is_flagged_stale():
    r = dash.trivy_status(FakeGH([run(age_days=dash.TRIVY_STALE_DAYS + 1)], ART, GOOD_ZIP), "o/r", "main", NOW)
    assert r.value["stale"] is True
