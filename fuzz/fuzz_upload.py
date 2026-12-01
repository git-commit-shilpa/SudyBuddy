"""Atheris (coverage-guided libFuzzer) target: the upload endpoint and its validation.

Drives the real FastAPI app (POST /api/v1/courses/{id}/materials) with fuzzed filenames and fuzzed documents. Offline: fake LLM,
fake transcriber, in-memory database. Run only inside the isolated container (see fuzz/README.md).
"""

import sys

import atheris
import harness

harness.configure_environment()
harness.quiet_logging()

with atheris.instrument_imports():
    from app.ingestion import parsers  # noqa: F401
    from app.main import app  # noqa: F401
    from app.routers import core  # noqa: F401


def main() -> None:
    atheris.Setup(sys.argv, harness.check_upload)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
