"""Export hash-pinned runtime requirements for the Docker image from pixi.lock.

    pixi run export-requirements          # (re)write docker/runtime-requirements.txt
    pixi run python scripts/export_requirements.py --check   # exit 1 if the committed file is out of date

pixi.lock stays the ONLY source of truth for Python dependency versions and hashes. The output is a generated view of it
(never edited by hand, never an independent lock): the runtime dependency closure of backend/pyproject.toml (no extras, so no dev
tools) for linux-64 and Python 3.12, with the sha256 that pixi.lock records for each wheel. `pip install --require-hashes`
then installs exactly those files and nothing else. scripts/check_deps_sync.py (`pixi run check-sync`, run in CI by the
dependency-sync job) calls the same code, so the file cannot drift from the lock.

Run it through Pixi (it needs PyYAML and packaging, both in the Pixi environment).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "pixi.lock"
OUT = ROOT / "docker" / "runtime-requirements.txt"
PLATFORM = "linux-64"  # the Docker image (Debian, x86_64)
ROOT_PACKAGE = "studybuddy-backend"


def _imports():
    try:
        import yaml
        from packaging.requirements import Requirement
        from packaging.utils import canonicalize_name
    except ImportError as e:  # pragma: no cover - environment problem, say how to fix it
        sys.exit(f"cannot import {e.name}: run this through Pixi (`pixi run export-requirements`)")
    return yaml, Requirement, canonicalize_name


def render(lock_path: Path = LOCK) -> str:
    """The text of docker/runtime-requirements.txt for the given pixi.lock."""
    yaml, Requirement, canon = _imports()
    lock = yaml.safe_load(lock_path.read_text(encoding="utf-8"))
    env_pkgs = lock["environments"]["default"]["packages"][PLATFORM]
    urls = {e["pypi"] for e in env_pkgs if "pypi" in e}
    entries = {}
    for p in lock["packages"]:
        if "pypi" in p and p["pypi"] in urls:
            entries[canon(p["name"])] = p
    py_full = next(
        e["conda"].rsplit("/", 1)[1].split("-")[1] for e in env_pkgs if "conda" in e and "/python-3" in e["conda"]
    )
    marker_env = {
        "python_version": ".".join(py_full.split(".")[:2]), "python_full_version": py_full,
        "implementation_name": "cpython", "platform_python_implementation": "CPython", "implementation_version": py_full,
        "sys_platform": "linux", "platform_system": "Linux", "os_name": "posix", "platform_machine": "x86_64",
        "platform_release": "", "platform_version": "",
    }

    root = entries[canon(ROOT_PACKAGE)]
    wanted: dict[str, set[str]] = {}  # canonical name -> extras requested by something in the closure
    queue = [(canon(ROOT_PACKAGE), frozenset())]  # the project itself, with no extras (dev tools are excluded)
    seen = set()
    while queue:
        name, extras = queue.pop()
        if (name, extras) in seen:
            continue
        seen.add((name, extras))
        entry = root if name == canon(ROOT_PACKAGE) else entries.get(name)
        if entry is None:
            raise SystemExit(f"pixi.lock has no {PLATFORM} wheel for required package {name!r}")
        for raw in entry.get("requires_dist", []):
            req = Requirement(raw)
            if req.marker is not None and not any(
                req.marker.evaluate({**marker_env, "extra": e}) for e in (extras or {""})
            ):
                continue
            dep = canon(req.name)
            wanted.setdefault(dep, set()).update(req.extras)
            queue.append((dep, frozenset(req.extras)))

    lines = [
        "# GENERATED from pixi.lock by scripts/export_requirements.py. Do not edit by hand.",
        "# pixi.lock is the only source of truth; `pixi run check-sync` (CI: dependency-sync) fails if this file is stale.",
        f"# Runtime dependency closure of backend/pyproject.toml (no extras), {PLATFORM}, Python {marker_env['python_version']}.",
        "# Installed with `pip install --require-hashes`: only these exact files are accepted.",
    ]
    for name in sorted(wanted):
        e = entries[name]
        lines.append(f"{e['name']}=={e['version']} \\")
        lines.append(f"    --hash=sha256:{e['sha256']}")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--check" in argv:
        current = OUT.read_text(encoding="utf-8").replace("\r\n", "\n") if OUT.exists() else ""
        if current != text:
            print(f"{OUT.relative_to(ROOT)} is out of date with pixi.lock: run `pixi run export-requirements` and commit it.")
            return 1
        print(f"{OUT.relative_to(ROOT)} matches pixi.lock.")
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)} ({text.count('--hash=')} packages)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
