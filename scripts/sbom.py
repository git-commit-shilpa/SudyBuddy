"""Generate and validate CycloneDX SBOMs for the backend (Python) and frontend (npm).

    pixi run sbom                      # writes sbom/backend.cdx.json and sbom/frontend.cdx.json
    pixi run sbom -- --out some/dir

Read-only with respect to the project: it never edits manifests/locks and never installs anything into the
Pixi environment. The CycloneDX tools are installed into a throw-away venv (Python) or run via `npm exec`
(npm) at pinned versions, so they are NOT project dependencies.

* Backend: `cyclonedx-py environment` inspects the interpreter running this script, i.e. the Pixi-managed
  environment, so the SBOM lists what is really installed (direct + transitive, incl. the dev extra).
* Frontend: `cyclonedx-npm --package-lock-only` reads frontend/package-lock.json (direct + transitive,
  incl. dev dependencies), so no `npm ci` is needed.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC_VERSION = "1.6"
# Pinned tool versions (tools only; not project dependencies). Bump deliberately.
CYCLONEDX_BOM = "cyclonedx-bom==9.0.0"
CYCLONEDX_NPM = "@cyclonedx/cyclonedx-npm@7.0.1"

# Components that must appear, otherwise the SBOM is almost certainly empty/incomplete.
EXPECT_PY = {"fastapi", "sqlalchemy", "pydantic", "starlette"}  # starlette is transitive
EXPECT_JS = {"react", "vite", "react-router-dom", "scheduler"}  # scheduler is transitive


def run(cmd: list[str], cwd: Path = ROOT) -> None:
    print(f"$ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)  # noqa: S603


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def venv_script(venv: Path, name: str) -> Path:
    return venv / ("Scripts/" + name + ".exe" if sys.platform == "win32" else "bin/" + name)


def gen_backend(out: Path, tools: Path) -> None:
    venv = tools / "venv"
    run([sys.executable, "-m", "venv", str(venv)])
    run([str(venv_python(venv)), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", CYCLONEDX_BOM])
    run(
        [
            str(venv_script(venv, "cyclonedx-py")),
            "environment",
            sys.executable,  # the Pixi environment's interpreter
            "--pyproject",
            str(ROOT / "backend" / "pyproject.toml"),
            "--mc-type",
            "application",
            "--sv",
            SPEC_VERSION,
            "--of",
            "JSON",
            "--validate",
            "-o",
            str(out),
        ]
    )


def gen_frontend(out: Path) -> None:
    npm = shutil.which("npm")
    if not npm:
        sys.exit("npm not found on PATH (run via `pixi run sbom`)")
    run(
        [
            npm,
            "exec",
            "--yes",
            f"--package={CYCLONEDX_NPM}",
            "--",
            "cyclonedx-npm",
            "--package-lock-only",
            "--spec-version",
            SPEC_VERSION,
            "--output-format",
            "JSON",
            # no --validate: the tool's validator needs optional ajv packages; validate() below covers it
            "--output-file",
            str(out),
        ],
        cwd=ROOT / "frontend",
    )


def validate(path: Path, tools: Path, expected: set[str]) -> None:
    """Independent schema validation (CycloneDX JSON schema, strict) plus completeness sanity checks."""
    code = (
        "import sys\n"
        "from cyclonedx.schema import SchemaVersion\n"
        "from cyclonedx.validation.json import JsonStrictValidator\n"
        "text = open(sys.argv[1], encoding='utf-8').read()\n"
        "err = JsonStrictValidator(SchemaVersion.V1_6).validate_str(text)\n"
        "if err:\n"
        "    print('SCHEMA INVALID:', err); sys.exit(1)\n"
    )
    run([str(venv_python(tools / "venv")), "-I", "-c", code, str(path)])

    bom = json.loads(path.read_text(encoding="utf-8"))
    if bom.get("bomFormat") != "CycloneDX" or bom.get("specVersion") != SPEC_VERSION:
        sys.exit(f"{path.name}: unexpected bomFormat/specVersion")
    comps = bom.get("components", [])
    names = {c.get("name", "").lower() for c in comps}
    missing = expected - names
    if missing:
        sys.exit(f"{path.name}: expected components missing: {sorted(missing)}")
    deps = bom.get("dependencies", [])
    if not deps:
        sys.exit(f"{path.name}: no dependency graph (transitive relationships) present")
    unversioned = [c["name"] for c in comps if not c.get("version")]
    if unversioned:
        sys.exit(f"{path.name}: components without a version: {unversioned[:10]}")
    print(f"OK  {path.name}: schema valid, {len(comps)} components, {len(deps)} dependency entries")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "sbom", help="output directory (default: ./sbom)")
    args = ap.parse_args()

    out: Path = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    backend, frontend = out / "backend.cdx.json", out / "frontend.cdx.json"

    with tempfile.TemporaryDirectory(prefix="studybuddy-sbom-") as tmp:
        tools = Path(tmp)
        gen_backend(backend, tools)
        gen_frontend(frontend)
        validate(backend, tools, EXPECT_PY)
        validate(frontend, tools, EXPECT_JS)
    print(f"\nSBOMs written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
