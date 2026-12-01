"""Build a consolidated Markdown security summary from GitHub's own security data.

    python scripts/security_dashboard.py --out security-dashboard        # in CI (GITHUB_TOKEN)
    GITHUB_TOKEN=$(gh auth token) python scripts/security_dashboard.py   # locally

Standard library only. Read-only: it only issues GET requests to api.github.com.

Privacy / safety rules baked in:
* Only COUNTS and public rule/workflow names are reported. Alert bodies, file paths, package names, advisory
  ids and secret values are never printed (secret-scanning alerts are counted, their `secret` field is never read).
* Credentials are never printed; error reports contain an HTTP status and a fixed explanation only.
* A metric that cannot be fetched is reported as "UNAVAILABLE (reason)", never as 0.

Tokens:
* GITHUB_TOKEN (workflow token: contents/actions/security-events read) covers CodeQL, Scorecard, workflow runs
  and SBOM artifacts.
* Dependabot and secret-scanning alerts are NOT readable with GITHUB_TOKEN. They need the optional env var
  SECURITY_ALERTS_TOKEN (fine-grained, read-only: "Dependabot alerts" + "Secret scanning alerts"). Without it
  those rows say UNAVAILABLE.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # so `trivy_report` imports when run as a script
import trivy_report  # noqa: E402

API = "https://api.github.com"
SEVERITIES = ["critical", "high", "medium", "low"]
SBOM_WORKFLOW = "sbom.yml"
SBOM_ARTIFACT = "sbom-cyclonedx"
SELF_WORKFLOW = "security-dashboard.yml"
TRIVY_WORKFLOW = "trivy-weekly.yml"
TRIVY_ARTIFACT = "trivy-weekly-report"
TRIVY_FILE = "trivy-weekly.json"
TRIVY_STALE_DAYS = 10  # the scan is weekly; older than this means it stopped running
DEPENDENCY_REVIEW_WORKFLOW = "dependency-review.yml"


@dataclass
class Result:
    """Either a value or the reason it is unavailable. `ok=False` must never be rendered as zero."""

    ok: bool
    value: object = None
    reason: str = ""


def unavailable(reason: str) -> Result:
    return Result(False, reason=reason)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ARG002
        return None


class GitHub:
    def __init__(self, token: str | None) -> None:
        self.token = token

    def _request(self, url: str, token: str | None, follow: bool = True):
        req = urllib.request.Request(url)  # noqa: S310 (https only)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "security-dashboard")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        opener = urllib.request.build_opener() if follow else urllib.request.build_opener(NoRedirect)
        return opener.open(req, timeout=30)

    def get(self, path: str, token: str | None = None, paged: bool = False) -> Result:
        """GET a JSON endpoint. Returns Result(value=json) or unavailable(<status-only reason>)."""
        token = token or self.token
        url = path if path.startswith("http") else f"{API}{path}"
        items: list = []
        try:
            while url:
                with self._request(url, token) as r:
                    body = json.loads(r.read().decode("utf-8"))
                    link = r.headers.get("Link", "")
                if not paged:
                    return Result(True, body)
                items.extend(body)
                m = re.search(r'<([^>]+)>;\s*rel="next"', link)
                url = m.group(1) if m else ""
                if len(items) >= 5000:  # safety cap
                    break
            return Result(True, items)
        except urllib.error.HTTPError as e:
            return unavailable(f"HTTP {e.code} from GitHub API")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            return unavailable(f"request failed ({type(e).__name__})")

    def download_zip(self, path: str) -> Result:
        """Download an artifact zip. The API answers with a redirect to blob storage, which must NOT get our token."""
        try:
            try:
                with self._request(f"{API}{path}", self.token, follow=False) as r:
                    data = r.read()
            except urllib.error.HTTPError as e:
                if e.code not in (301, 302, 303, 307, 308):
                    return unavailable(f"HTTP {e.code} from GitHub API")
                with self._request(e.headers["Location"], None) as r:  # signed URL, no Authorization header
                    data = r.read()
            return Result(True, data)
        except (urllib.error.URLError, TimeoutError) as e:
            return unavailable(f"download failed ({type(e).__name__})")


# ---------------------------------------------------------------- helpers
def parse_ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def fmt_ts(s: str | None) -> str:
    return parse_ts(s).strftime("%Y-%m-%d %H:%M UTC") if s else "n/a"


def na(reason: str) -> str:
    return f"⚠️ **UNAVAILABLE** — {reason}"


def severity_table(counts: Counter, extra_label: str = "other / unrated") -> str:
    rows = [(s.capitalize(), counts.get(s, 0)) for s in SEVERITIES]
    other = sum(v for k, v in counts.items() if k not in SEVERITIES)
    rows.append((extra_label, other))
    total = sum(v for _, v in rows)
    body = "\n".join(f"| {k} | {v} |" for k, v in rows)
    return f"| Severity | Open alerts |\n|---|---:|\n{body}\n| **Total** | **{total}** |"


STATUS_ICON = {"success": "✅", "failure": "❌", "startup_failure": "❌", "cancelled": "⚪", "skipped": "⚪"}


def icon(conclusion: str | None) -> str:
    return STATUS_ICON.get(conclusion or "", "🟡")


# ---------------------------------------------------------------- collectors
def code_scanning(gh: GitHub, repo: str, branch: str, tool: str) -> tuple[Result, str | None]:
    """Open alert counts for one code-scanning tool + date of its latest analysis on the default branch."""
    ref = f"refs/heads/{branch}"
    an = gh.get(f"/repos/{repo}/code-scanning/analyses?tool_name={tool}&ref={ref}&per_page=1")
    if not an.ok:
        return unavailable(f"{an.reason} (token needs security-events: read)"), None
    if not an.value:
        # No analysis => we cannot claim "0 alerts".
        return unavailable(f"no {tool} analysis has been uploaded for `{branch}`"), None
    last = an.value[0]["created_at"]
    res = gh.get(f"/repos/{repo}/code-scanning/alerts?tool_name={tool}&ref={ref}&state=open&per_page=100", paged=True)
    if not res.ok:
        return unavailable(res.reason), last
    counts: Counter = Counter()
    rules: Counter = Counter()
    for a in res.value:
        rule = a.get("rule") or {}
        counts[rule.get("security_severity_level") or f"{rule.get('severity', 'unknown')} (no CVSS)"] += 1
        rules[rule.get("name") or rule.get("id") or "unknown"] += 1
    return Result(True, {"counts": counts, "rules": rules}), last


def alerts_by_severity(gh: GitHub, repo: str, kind: str, token: str | None) -> Result:
    """Dependabot / secret-scanning alerts. Values are only counted; bodies are discarded unread."""
    if not token:
        return unavailable("alerts token not provided to this run (GITHUB_TOKEN cannot read these alerts; the optional secret `SECURITY_ALERTS_TOKEN` is only given to scheduled/manual runs on the default branch, see docs/SECURITY_DASHBOARD.md)")
    path = {"dependabot": "dependabot/alerts", "secret": "secret-scanning/alerts"}[kind]
    res = gh.get(f"/repos/{repo}/{path}?state=open&per_page=100", token=token, paged=True)
    if not res.ok:
        return unavailable(f"{res.reason} (alerts token lacks access or the feature is disabled)")
    if kind == "secret":
        return Result(True, len(res.value))
    return Result(True, Counter((a.get("security_advisory") or {}).get("severity", "unknown") for a in res.value))


def latest_run(gh: GitHub, repo: str, workflow: str | int, branch: str | None) -> Result:
    q = "per_page=5&status=completed" + (f"&branch={branch}" if branch else "")
    res = gh.get(f"/repos/{repo}/actions/workflows/{workflow}/runs?{q}")
    if not res.ok:
        return unavailable(f"{res.reason} (token needs actions: read)")
    runs = res.value.get("workflow_runs", [])
    if not runs:
        return unavailable("no completed runs" + (f" on `{branch}`" if branch else ""))
    return Result(True, runs[0])


def workflow_statuses(gh: GitHub, repo: str, branch: str) -> Result:
    wfs = gh.get(f"/repos/{repo}/actions/workflows?per_page=100")
    if not wfs.ok:
        return unavailable(f"{wfs.reason} (token needs actions: read)")
    rows = []
    for wf in wfs.value.get("workflows", []):
        if wf["state"] != "active" or wf["path"].endswith(SELF_WORKFLOW):
            continue
        run = latest_run(gh, repo, wf["id"], branch)
        rows.append((wf["name"], run))
    return Result(True, rows)


def sbom_status(gh: GitHub, repo: str, branch: str) -> Result:
    run = latest_run(gh, repo, SBOM_WORKFLOW, branch)
    if not run.ok:
        return unavailable(f"SBOM workflow: {run.reason}")
    r = run.value
    info = {"conclusion": r["conclusion"], "when": r["updated_at"], "url": r["html_url"], "files": None}
    if r["conclusion"] != "success":
        return Result(True, info)
    arts = gh.get(f"/repos/{repo}/actions/runs/{r['id']}/artifacts")
    match = [a for a in (arts.value or {}).get("artifacts", []) if a["name"] == SBOM_ARTIFACT] if arts.ok else []
    if not match or match[0].get("expired"):
        info["files"] = unavailable("artifact missing or expired, so component counts cannot be read")
        return Result(True, info)
    z = gh.download_zip(f"/repos/{repo}/actions/artifacts/{match[0]['id']}/zip")
    if not z.ok:
        info["files"] = unavailable(z.reason)
        return Result(True, info)
    files = {}
    with zipfile.ZipFile(io.BytesIO(z.value)) as zf:
        for name in sorted(n for n in zf.namelist() if n.endswith(".cdx.json")):
            try:
                bom = json.loads(zf.read(name))
                ok = bom.get("bomFormat") == "CycloneDX"
                files[name] = (ok, bom.get("specVersion"), len(bom.get("components", [])))
            except (json.JSONDecodeError, UnicodeDecodeError):
                files[name] = (False, None, None)
    info["files"] = Result(True, files) if files else unavailable("artifact contains no *.cdx.json files")
    return Result(True, info)


def trivy_status(gh: GitHub, repo: str, branch: str, now: datetime) -> Result:
    """Counts from the latest weekly report-only Trivy scan (includes vulnerabilities that have no fix yet)."""
    run = latest_run(gh, repo, TRIVY_WORKFLOW, branch)
    if not run.ok:
        return unavailable(f"weekly Trivy scan: {run.reason} (it runs weekly and can be started manually)")
    r = run.value
    info = {"conclusion": r["conclusion"], "when": r["updated_at"], "url": r["html_url"], "summary": None,
            "stale": (now - parse_ts(r["updated_at"])).days > TRIVY_STALE_DAYS}
    if r["conclusion"] != "success":
        return Result(True, info)
    arts = gh.get(f"/repos/{repo}/actions/runs/{r['id']}/artifacts")
    match = [a for a in (arts.value or {}).get("artifacts", []) if a["name"] == TRIVY_ARTIFACT] if arts.ok else []
    if not match or match[0].get("expired"):
        info["summary"] = unavailable("artifact missing or expired, so counts cannot be read")
        return Result(True, info)
    z = gh.download_zip(f"/repos/{repo}/actions/artifacts/{match[0]['id']}/zip")
    if not z.ok:
        info["summary"] = unavailable(z.reason)
        return Result(True, info)
    try:
        with zipfile.ZipFile(io.BytesIO(z.value)) as zf:
            info["summary"] = Result(True, trivy_report.summarize(json.loads(zf.read(TRIVY_FILE))))
    except (KeyError, zipfile.BadZipFile, ValueError):  # missing file, bad zip, bad JSON or not a Trivy report
        info["summary"] = unavailable(f"artifact does not contain a readable {TRIVY_FILE}")
    return Result(True, info)


# ---------------------------------------------------------------- rendering
def render(repo: str, branch: str, gh: GitHub, alerts_token: str | None) -> str:
    now = datetime.now(UTC)
    cq, cq_date = code_scanning(gh, repo, branch, "CodeQL")
    sc, sc_date = code_scanning(gh, repo, branch, "Scorecard")
    dep = alerts_by_severity(gh, repo, "dependabot", alerts_token)
    sec = alerts_by_severity(gh, repo, "secret", alerts_token)
    dr = latest_run(gh, repo, DEPENDENCY_REVIEW_WORKFLOW, None)
    sbom = sbom_status(gh, repo, branch)
    trivy = trivy_status(gh, repo, branch, now)
    wfs = workflow_statuses(gh, repo, branch)

    dates = [d for d in (cq_date, sc_date) if d]
    last_assessment = max(dates, key=parse_ts) if dates else None
    head = gh.get(f"/repos/{repo}/branches/{branch}")
    head_sha = head.value["commit"]["sha"][:7] if head.ok else None
    head_note = f" (head `{head_sha}`)" if head_sha else " (head commit unavailable)"
    triggered = os.environ.get("GITHUB_HEAD_REF") or os.environ.get("GITHUB_REF_NAME")
    trigger_note = f" · triggered from `{triggered}`; all data below is for `{branch}`, not the triggering ref" if triggered and triggered != branch else ""
    run_url = ""
    if os.environ.get("GITHUB_SERVER_URL") and os.environ.get("GITHUB_RUN_ID"):
        run_url = f"{os.environ['GITHUB_SERVER_URL']}/{repo}/actions/runs/{os.environ['GITHUB_RUN_ID']}"

    out = [
        f"# 🛡️ Security dashboard — `{repo}`",
        "",
        f"**Assessed branch:** `{branch}`{head_note}",
        "",
        f"Generated {now:%Y-%m-%d %H:%M UTC}{trigger_note}" + (f" · [workflow run]({run_url})" if run_url else ""),
        "",
        "> Counts only: no alert details, package names, advisory ids or secret values are included. "
        "Metrics marked ⚠️ **UNAVAILABLE** could not be read; they are *not* zero.",
        "",
        f"**Last security assessment:** {fmt_ts(last_assessment) if last_assessment else na('no CodeQL or Scorecard analysis found')}"
        + (" (newest CodeQL / Scorecard analysis)" if last_assessment else ""),
        "",
        "## Overview",
        "",
        "| Metric | Status |",
        "|---|---|",
    ]

    def total(r: Result, key: str | None = None) -> str:
        if not r.ok:
            return "⚠️ UNAVAILABLE"
        counts = r.value[key] if key else r.value
        return str(counts if isinstance(counts, int) else sum(counts.values())) + " open"

    out.append(f"| CodeQL alerts | {total(cq, 'counts')} |")
    out.append(f"| Dependabot alerts | {total(dep)} |")
    out.append(f"| Secret scanning alerts | {total(sec)} |")
    out.append(f"| OpenSSF Scorecard findings | {total(sc, 'counts')} |")
    out.append(
        "| Dependency review (latest run) | "
        + (f"{icon(dr.value['conclusion'])} {dr.value['conclusion']}" if dr.ok else "⚠️ UNAVAILABLE")
        + " |"
    )
    if sbom.ok:
        out.append(f"| CycloneDX SBOM workflow | {icon(sbom.value['conclusion'])} {sbom.value['conclusion']} |")
    else:
        out.append("| CycloneDX SBOM workflow | ⚠️ UNAVAILABLE |")
    if trivy.ok and trivy.value["summary"] is not None and trivy.value["summary"].ok:
        out.append(f"| Container image, weekly Trivy (incl. unfixed) | {trivy_report.one_line(trivy.value['summary'].value)}"
                   + (" ⚠️ STALE" if trivy.value["stale"] else "") + " |")
    elif trivy.ok:
        out.append(f"| Container image, weekly Trivy (incl. unfixed) | {icon(trivy.value['conclusion'])} {trivy.value['conclusion']}, no counts |")
    else:
        out.append("| Container image, weekly Trivy (incl. unfixed) | ⚠️ UNAVAILABLE |")

    # --- code scanning
    out += ["", "## CodeQL alerts by severity", ""]
    out.append(severity_table(cq.value["counts"]) if cq.ok else na(cq.reason))
    if cq_date:
        out.append(f"\nLatest CodeQL analysis: {fmt_ts(cq_date)}")

    out += ["", "## Dependabot alerts by severity", ""]
    out.append(severity_table(dep.value) if dep.ok else na(dep.reason))

    out += ["", "## Secret scanning alerts", ""]
    out.append(f"**{sec.value}** open alert(s). Values are never read or shown." if sec.ok else na(sec.reason))

    out += ["", "## OpenSSF Scorecard findings", ""]
    if sc.ok:
        out.append(severity_table(sc.value["counts"]))
        if sc.value["rules"]:
            out += ["", "Failing checks (public Scorecard check names):", ""]
            out += [f"- {name} ×{n}" for name, n in sorted(sc.value["rules"].items())]
        if sc_date:
            out.append(f"\nLatest Scorecard analysis: {fmt_ts(sc_date)}")
    else:
        out.append(na(sc.reason))

    out += ["", "## Dependency review", ""]
    if dr.ok:
        r = dr.value
        out.append(
            f"Latest run: {icon(r['conclusion'])} **{r['conclusion']}** on {fmt_ts(r['updated_at'])} "
            f"([run]({r['html_url']})). Dependency review only evaluates pull requests, so it has no standing "
            "alert count; this is the status of the most recent PR check."
        )
    else:
        out.append(na(dr.reason))

    out += ["", "## CycloneDX SBOM", ""]
    if sbom.ok:
        s = sbom.value
        out.append(f"Latest `{SBOM_WORKFLOW}` run on `{branch}`: {icon(s['conclusion'])} **{s['conclusion']}** on "
                   f"{fmt_ts(s['when'])} ([run]({s['url']}))\n")
        files = s["files"]
        if files is None:
            out.append("No components counted because the run did not succeed.")
        elif files.ok:
            out += ["| File | CycloneDX format | Spec | Components |", "|---|---|---|---:|"]
            for name, (ok, spec, n) in files.value.items():
                out.append(f"| `{name}` | {'✅' if ok else '❌'} | {spec or 'n/a'} | {n if n is not None else 'n/a'} |")
        else:
            out.append(na(files.reason))
    else:
        out.append(na(sbom.reason))

    out += ["", "## Container image scan: weekly Trivy report (includes vulnerabilities with no fix yet)", ""]
    if trivy.ok:
        t = trivy.value
        out.append(f"Latest `{TRIVY_WORKFLOW}` run on `{branch}`: {icon(t['conclusion'])} **{t['conclusion']}** on "
                   f"{fmt_ts(t['when'])} ([run]({t['url']}))"
                   + (f" ⚠️ **STALE: older than {TRIVY_STALE_DAYS} days, the weekly scan may have stopped running**" if t["stale"] else "")
                   + "\n")
        sm = t["summary"]
        if sm is None:
            out.append("No counts because the run did not succeed.")
        elif sm.ok:
            out.append(trivy_report.to_markdown(sm.value, heading=False))
        else:
            out.append(na(sm.reason))
    else:
        out.append(na(trivy.reason))

    out += ["", f"## Security workflow status (latest run on `{branch}`)", ""]
    if wfs.ok:
        out += ["| Workflow | Result | When |", "|---|---|---|"]
        for name, run in wfs.value:
            if run.ok:
                r = run.value
                out.append(f"| {name} | {icon(r['conclusion'])} {r['conclusion']} | [{fmt_ts(r['updated_at'])}]({r['html_url']}) |")
            else:
                out.append(f"| {name} | ⚠️ UNAVAILABLE — {run.reason} | n/a |")
    else:
        out.append(na(wfs.reason))
    out.append("")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), help="owner/name (default: $GITHUB_REPOSITORY)")
    ap.add_argument("--branch", default=os.environ.get("DASHBOARD_BRANCH"), help="branch to report on (default: repo default)")
    ap.add_argument("--out", type=Path, default=Path("security-dashboard"), help="output directory")
    args = ap.parse_args()
    if not args.repo:
        sys.exit("--repo owner/name (or GITHUB_REPOSITORY) is required")

    gh = GitHub(os.environ.get("GITHUB_TOKEN"))
    branch = args.branch
    if not branch:
        meta = gh.get(f"/repos/{args.repo}")
        if not meta.ok:
            sys.exit(f"cannot read repository metadata: {meta.reason}")
        branch = meta.value["default_branch"]

    md = render(args.repo, branch, gh, os.environ.get("SECURITY_ALERTS_TOKEN") or None)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "security-dashboard.md").write_text(md, encoding="utf-8")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
