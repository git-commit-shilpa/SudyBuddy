"""Summarise a Trivy JSON report as COUNTS only.

    python scripts/trivy_report.py trivy-weekly.json >> "$GITHUB_STEP_SUMMARY"

Standard library only. Used by the weekly report-only scan (.github/workflows/trivy-weekly.yml) and by
scripts/security_dashboard.py. Like the dashboard, it never prints CVE ids, package names or file paths: only counts by
severity, split into "has a fix" and "no fix yet", because the merge gate (`image-scan` in security.yml) ignores the
latter and this report exists to keep that exposure visible.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]
GATE_SEVERITIES = {"CRITICAL", "HIGH"}  # what image-scan fails on (when a fix exists)


def summarize(report: dict) -> dict:
    """Count vulnerabilities in a Trivy JSON report (schema version 2).

    Returns {"total": {sev: n}, "unfixed": {sev: n}, "fixable": {sev: n}, "by_class": {class: n}, "created": str|None}.
    A vulnerability is "fixable" when Trivy lists a fixed version, otherwise "unfixed" (affected / fix deferred / will not fix).
    """
    if not isinstance(report, dict) or "Results" not in report and "SchemaVersion" not in report:
        raise ValueError("not a Trivy JSON report")
    total, unfixed, fixable, by_class = Counter(), Counter(), Counter(), Counter()
    for result in report.get("Results") or []:
        for v in result.get("Vulnerabilities") or []:
            sev = str(v.get("Severity", "UNKNOWN")).upper()
            if sev not in SEVERITIES:
                sev = "UNKNOWN"
            total[sev] += 1
            (fixable if v.get("FixedVersion") else unfixed)[sev] += 1
            by_class[result.get("Class") or "other"] += 1
    return {
        "total": dict(total),
        "unfixed": dict(unfixed),
        "fixable": dict(fixable),
        "by_class": dict(by_class),
        "created": report.get("CreatedAt"),
    }


def gate_would_fail(s: dict) -> int:
    """HIGH/CRITICAL findings that have a fix: exactly what the merge gate (ignore-unfixed) fails on."""
    return sum(n for sev, n in s["fixable"].items() if sev in GATE_SEVERITIES)


def one_line(s: dict) -> str:
    t, u = s["total"], s["unfixed"]
    hc = sum(t.get(k, 0) for k in GATE_SEVERITIES)
    hc_unfixed = sum(u.get(k, 0) for k in GATE_SEVERITIES)
    return (f"{t.get('CRITICAL', 0)} critical, {t.get('HIGH', 0)} high ({hc_unfixed} of {hc} high/critical have no fix yet); "
            f"{sum(t.values())} in total")


def to_markdown(s: dict, heading: bool = True) -> str:
    rows = ["| Severity | Total | With a fix | No fix yet |", "|---|---:|---:|---:|"]
    for sev in SEVERITIES:
        rows.append(f"| {sev.title()} | {s['total'].get(sev, 0)} | {s['fixable'].get(sev, 0)} | {s['unfixed'].get(sev, 0)} |")
    rows.append(
        f"| **All** | **{sum(s['total'].values())}** | **{sum(s['fixable'].values())}** | **{sum(s['unfixed'].values())}** |")
    classes = ", ".join(f"{k}: {v}" for k, v in sorted(s["by_class"].items())) or "none"
    return "\n".join([
        *(["## Trivy weekly report (report only, includes vulnerabilities with no fix yet)", ""] if heading else []),
        "Counts only; CVE ids and package names are in the uploaded `trivy-weekly-report` artifact.",
        "The merge gate (`image-scan`) fails on HIGH/CRITICAL findings **that have a fix**; this report also lists those without one.",
        "",
        *rows,
        "",
        f"By target class: {classes}.",
        f"HIGH/CRITICAL findings with a fix (what the gate fails on): **{gate_would_fail(s)}**.",
        "",
    ])


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.exit("usage: trivy_report.py <trivy.json>")
    try:
        s = summarize(json.loads(Path(argv[1]).read_text(encoding="utf-8")))
    except (OSError, ValueError) as e:  # ValueError covers JSON errors too
        sys.exit(f"cannot summarise Trivy report: {type(e).__name__}")
    print(to_markdown(s))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
