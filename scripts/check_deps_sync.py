"""Verify dependency manifests and lock files agree. Read-only: never modifies files.

Checks
  1. frontend/package.json  <->  frontend/package-lock.json  (every declared dep is locked, ranges match)
  2. backend/pyproject.toml <->  pixi.toml                  (pixi must install the backend package, so
                                                             pyproject stays the single source of truth)
  3. pixi.lock freshness                                    (exists, and is not older than the manifests)
  4. Python pins: every runtime dependency has an upper bound
  5. docker/runtime-requirements.txt (hash-pinned, generated from pixi.lock) is up to date

Exit code 0 = in sync, 1 = problems found.   Usage: python scripts/check_deps_sync.py
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
problems: list[str] = []
notes: list[str] = []


def check_npm() -> None:
    pkg = json.loads((ROOT / "frontend/package.json").read_text("utf-8"))
    lock_path = ROOT / "frontend/package-lock.json"
    if not lock_path.exists():
        problems.append("frontend/package-lock.json is missing — run `npm install` in frontend/")
        return
    lock = json.loads(lock_path.read_text("utf-8"))
    root = lock.get("packages", {}).get("", {})
    for section in ("dependencies", "devDependencies"):
        declared, locked = pkg.get(section, {}), root.get(section, {})
        for name, rng in declared.items():
            if name not in locked:
                problems.append(f"npm: {name} is in package.json ({section}) but not in package-lock.json")
            elif locked[name] != rng:
                problems.append(f"npm: {name} range differs — package.json '{rng}' vs lock '{locked[name]}'")
            elif f"node_modules/{name}" not in lock.get("packages", {}):
                problems.append(f"npm: {name} has no resolved entry in package-lock.json")
        for name in locked:
            if name not in declared:
                problems.append(f"npm: {name} is in package-lock.json but not in package.json ({section})")
    notes.append(f"npm: {len(pkg.get('dependencies', {}))} runtime + {len(pkg.get('devDependencies', {}))} dev deps checked")


def check_python() -> None:
    py = tomllib.loads((ROOT / "backend/pyproject.toml").read_text("utf-8"))
    deps = py["project"]["dependencies"] + [d for g in py["project"].get("optional-dependencies", {}).values() for d in g]
    for d in deps:
        if not re.search(r"<\d", d):
            problems.append(f"python: '{d}' has no upper version bound")
    pixi = tomllib.loads((ROOT / "pixi.toml").read_text("utf-8"))
    entry = pixi.get("pypi-dependencies", {}).get(py["project"]["name"])
    if not entry or entry.get("path") != "backend":
        problems.append("pixi.toml must install the backend via [pypi-dependencies] "
                        f"{py['project']['name']} = {{ path = \"backend\", editable = true }}")
    extra = [k for k in pixi.get("pypi-dependencies", {}) if k != py["project"]["name"]]
    if extra:
        problems.append(f"pixi.toml declares Python deps directly ({', '.join(extra)}); move them to pyproject.toml")
    notes.append(f"python: {len(deps)} dependencies checked")


def check_pixi_lock() -> None:
    lock = ROOT / "pixi.lock"
    if not lock.exists():
        problems.append("pixi.lock is missing — run `pixi install` and commit pixi.lock")
        return
    newest = max((ROOT / f).stat().st_mtime for f in ("pixi.toml", "backend/pyproject.toml"))
    if lock.stat().st_mtime < newest - 1:  # heuristic only (a no-op edit also triggers it); CI's `pixi install --locked` is exact
        notes.append("WARN pixi.lock is older than pixi.toml / pyproject.toml — if you changed dependencies run `pixi install`")
    text = lock.read_text("utf-8", errors="ignore").lower()
    py = tomllib.loads((ROOT / "backend/pyproject.toml").read_text("utf-8"))
    for d in py["project"]["dependencies"]:
        name = re.split(r"[<>=\[ ]", d, maxsplit=1)[0].lower().replace("_", "-")
        if name not in text:
            problems.append(f"pixi.lock does not mention '{name}' — run `pixi install`")


def check_runtime_requirements() -> None:
    """docker/runtime-requirements.txt is a generated view of pixi.lock (hash-pinned for the Docker image); it must not drift."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import export_requirements

    try:
        expected = export_requirements.render()
    except SystemExit as e:  # PyYAML / packaging missing: not running through Pixi
        problems.append(f"cannot verify docker/runtime-requirements.txt: {e}")
        return
    out = export_requirements.OUT
    current = out.read_text("utf-8").replace(chr(13) + chr(10), chr(10)) if out.exists() else ""
    if current != expected:
        problems.append("docker/runtime-requirements.txt is out of date with pixi.lock — run `pixi run export-requirements` and commit it")
    else:
        notes.append("docker/runtime-requirements.txt matches pixi.lock (hash-pinned Docker runtime dependencies)")


def main() -> int:
    check_npm()
    check_python()
    check_pixi_lock()
    check_runtime_requirements()
    for n in notes:
        print(f"ok   {n}")
    for p in problems:
        print(f"FAIL {p}")
    print("\nDependency manifests and lock files are in sync." if not problems else f"\n{len(problems)} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
