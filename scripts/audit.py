"""Run every security check in one go. Read-only: reports, never changes dependencies.

    python scripts/audit.py            # pip-audit + npm audit + bandit (+ sync check)
Exit code is non-zero if any check reports a problem.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
NPM = shutil.which("npm") or "npm"


def run(title: str, cmd: list[str], cwd: Path = ROOT) -> bool:
    print(f"\n=== {title} ===\n$ {' '.join(cmd)}")
    r = subprocess.run(cmd, cwd=cwd, check=False)  # noqa: S603
    print(f"-> {'OK' if r.returncode == 0 else 'PROBLEMS FOUND'}")
    return r.returncode == 0


def main() -> int:
    results = {
        "dependency manifests in sync": run("Manifest / lock sync", [PY, "scripts/check_deps_sync.py"]),
        "pip-audit (Python CVEs)": run("pip-audit", [PY, "-m", "pip_audit", "--skip-editable"], ROOT),
        "npm audit (JS CVEs)": run("npm audit", [NPM, "audit", "--audit-level=low"], ROOT / "frontend"),
        "bandit (insecure code patterns)": run("bandit", [PY, "-m", "bandit", "-q", "-r", "backend/app", "-ll"]),
    }
    print("\n=== Summary ===")
    for k, ok in results.items():
        print(f"{'PASS' if ok else 'FAIL'}  {k}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
