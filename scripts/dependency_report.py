"""Read-only dependency health report used by the /dependabot Claude skill.

Detects vulnerable dependencies (pip-audit + npm audit), compares DECLARED vs LOCKED vs INSTALLED
versions for Python and npm, and prints recommended fixes as text. It never edits, installs or
upgrades anything.

    python scripts/dependency_report.py                    # human-readable report
    python scripts/dependency_report.py --json > before.json
    python scripts/dependency_report.py --compare before.json   # verify remediation vs an earlier --json run

Exit code: 0 clean, 1 vulnerabilities or version drift found.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tomllib
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NPM = shutil.which("npm") or "npm"
SEV = {"critical": 4, "high": 3, "moderate": 2, "low": 1, "info": 0, "unknown": 1}


def sh(cmd: list[str], cwd: Path = ROOT) -> tuple[int, str]:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)  # noqa: S603
    return r.returncode, r.stdout


def norm(n: str) -> str:
    return re.sub(r"[-_.]+", "-", n).lower()


def vtuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v.split("-")[0])[:3])


def in_python_spec(version: str, spec: str) -> bool:
    try:
        from packaging.specifiers import SpecifierSet

        return version in SpecifierSet(spec)
    except Exception:  # noqa: BLE001
        return True


# ------------------------------------------------------------------ python
def python_section() -> dict:
    py = tomllib.loads((ROOT / "backend/pyproject.toml").read_text("utf-8"))["project"]
    declared = list(py["dependencies"]) + [d for g in py.get("optional-dependencies", {}).values() for d in g]
    rows = []
    for d in declared:
        m = re.match(r"^([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*(.*)$", d)
        name, spec = norm(m.group(1)), m.group(3).strip()
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            installed = None
        rows.append({"name": name, "declared": spec or "*", "installed": installed,
                     "status": "NOT INSTALLED" if installed is None else
                     ("ok" if in_python_spec(installed, spec) else "OUTSIDE DECLARED RANGE")})
    code, out = sh([sys.executable, "-m", "pip_audit", "--skip-editable", "-f", "json", "--progress-spinner", "off"])
    vulns, error, seen = [], None, set()
    try:
        for dep in json.loads(out).get("dependencies", []):
            for v in dep.get("vulns", []):
                if (dep["name"], v["id"]) in seen:  # pip-audit can report one advisory several times
                    continue
                seen.add((dep["name"], v["id"]))
                spec = next((r["declared"] for r in rows if r["name"] == norm(dep["name"])), "")
                fixes = v.get("fix_versions") or []
                vulns.append({"name": dep["name"], "installed": dep["version"], "id": v["id"],
                              "aliases": v.get("aliases", []), "severity": "unknown", "fix_versions": fixes,
                              "direct": any(r["name"] == norm(dep["name"]) for r in rows),
                              "fix_in_range": bool(fixes) and any(in_python_spec(f, spec) for f in fixes) if spec else bool(fixes)})
    except (json.JSONDecodeError, KeyError):
        error = f"pip-audit failed (exit {code}) — is it installed and are you online?"
    return {"packages": rows, "vulnerabilities": vulns, "error": error}


# ------------------------------------------------------------------ npm
def npm_section() -> dict:
    fe = ROOT / "frontend"
    pkg = json.loads((fe / "package.json").read_text("utf-8"))
    lock = json.loads((fe / "package-lock.json").read_text("utf-8")) if (fe / "package-lock.json").exists() else {}
    rows = []
    for sect in ("dependencies", "devDependencies"):
        for name, rng in pkg.get(sect, {}).items():
            locked = lock.get("packages", {}).get(f"node_modules/{name}", {}).get("version")
            nm = fe / "node_modules" / name / "package.json"
            installed = json.loads(nm.read_text("utf-8")).get("version") if nm.exists() else None
            status = ("NOT INSTALLED" if installed is None else "LOCK MISSING" if locked is None
                      else "INSTALLED != LOCKED (run npm ci)" if installed != locked else "ok")
            rows.append({"name": name, "section": sect, "declared": rng, "locked": locked, "installed": installed, "status": status})
    code, out = sh([NPM, "audit", "--json"], fe)
    vulns, error = [], None
    try:
        data = json.loads(out)
        for name, v in data.get("vulnerabilities", {}).items():
            fix = v.get("fixAvailable")
            vulns.append({"name": name, "severity": v.get("severity", "unknown"), "range": v.get("range"),
                          "direct": bool(v.get("isDirect")),
                          "via": [x if isinstance(x, str) else x.get("title", "") for x in v.get("via", [])][:3],
                          "fix": ("none available" if fix is False else "npm audit fix (non-breaking)" if fix is True
                                  else f"upgrade {fix['name']} to {fix['version']}" + (" (BREAKING)" if fix.get("isSemVerMajor") else ""))})
    except (json.JSONDecodeError, KeyError):
        error = f"npm audit failed (exit {code}) — are you online?"
    return {"packages": rows, "vulnerabilities": vulns, "error": error}


# ------------------------------------------------------------------ report
def recommendations(rep: dict) -> list[str]:
    out = []
    for v in sorted(rep["python"]["vulnerabilities"], key=lambda x: x["name"]):
        if v["fix_versions"]:
            fix = min(v["fix_versions"], key=vtuple)
            how = ("it satisfies the declared range, so `pixi update` / `pip install -U` is enough"
                   if v["fix_in_range"] else f"raise the lower bound in backend/pyproject.toml to `>={fix}` (and widen the cap if needed)")
            out.append(f"[python] {v['name']} {v['installed']} — {v['id']}: upgrade to {fix}; {how}. Then `pixi install` to refresh pixi.lock.")
        else:
            out.append(f"[python] {v['name']} {v['installed']} — {v['id']}: no fixed version published; consider an alternative, a mitigation, or document the accepted risk.")
    for v in sorted(rep["npm"]["vulnerabilities"], key=lambda x: -SEV.get(x["severity"], 0)):
        out.append(f"[npm] {v['name']} ({v['severity']}{', direct' if v['direct'] else ', transitive'}): {v['fix']}. Then `npm install` to refresh package-lock.json.")
    for sect in ("python", "npm"):
        for p in rep[sect]["packages"]:
            if p["status"] not in ("ok",):
                out.append(f"[{sect}] {p['name']}: {p['status']} (declared {p['declared']}, installed {p['installed']})")
    return out


def build() -> dict:
    rep = {"python": python_section(), "npm": npm_section()}
    rep["recommendations"] = recommendations(rep)
    rep["clean"] = not (rep["python"]["vulnerabilities"] or rep["npm"]["vulnerabilities"]
                        or any(p["status"] != "ok" for s in ("python", "npm") for p in rep[s]["packages"])
                        or rep["python"]["error"] or rep["npm"]["error"])
    return rep


def vuln_keys(rep: dict) -> set[str]:
    return ({f"py:{v['name']}:{v['id']}" for v in rep["python"]["vulnerabilities"]}
            | {f"npm:{v['name']}" for v in rep["npm"]["vulnerabilities"]})


def print_report(rep: dict) -> None:
    for sect, label in (("python", "Python (backend/pyproject.toml)"), ("npm", "npm (frontend/package.json)")):
        s = rep[sect]
        print(f"\n== {label} ==")
        if s["error"]:
            print(f"!! {s['error']}")
        print(f"{'package':32} {'declared':18} {'locked':10} {'installed':10} status")
        for p in s["packages"]:
            print(f"{p['name']:32} {p['declared']:18} {str(p.get('locked') or '-'):10} {str(p['installed'] or '-'):10} {p['status']}")
        print(f"\nVulnerabilities: {len(s['vulnerabilities'])}")
        for v in s["vulnerabilities"]:
            print("  -", {k: v[k] for k in v if k in ("name", "installed", "id", "severity", "fix_versions", "fix", "direct")})
    print("\n== Recommended fixes (nothing has been changed) ==")
    print("\n".join(f"{i}. {r}" for i, r in enumerate(rep["recommendations"], 1)) or "None — everything is clean.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--compare", type=Path, help="earlier --json output to verify remediation against")
    a = ap.parse_args()
    rep = build()
    if a.json:
        print(json.dumps(rep, indent=2))
        return 0 if rep["clean"] else 1
    print_report(rep)
    if a.compare:
        before = json.loads(a.compare.read_text("utf-8-sig"))
        b, n = vuln_keys(before), vuln_keys(rep)
        print("\n== Remediation check vs earlier report ==")
        print(f"fixed ({len(b - n)}): {sorted(b - n)}\nstill present ({len(b & n)}): {sorted(b & n)}\nnew ({len(n - b)}): {sorted(n - b)}")
        print("VERIFIED: no regressions and nothing left." if not n else "NOT FULLY REMEDIATED.")
    return 0 if rep["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
