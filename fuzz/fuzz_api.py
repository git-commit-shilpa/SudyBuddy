"""Atheris (coverage-guided libFuzzer) target: every JSON route of the HTTP API.

Request bodies are generated from the app's own OpenAPI schema (usually well-typed but fuzzed, sometimes deliberately wrong),
path ids are real, boundary and junk values. The invariant: a clean 4xx or success, never a 5xx, a stack trace or a server path.
Offline: fake LLM, in-memory database. Run only inside the isolated container (see fuzz/README.md).
"""

import sys

import atheris
import harness

harness.configure_environment()
harness.quiet_logging()

with atheris.instrument_imports():
    from app.main import app  # noqa: F401
    from app.routers import content, core  # noqa: F401
    from app.services import generation  # noqa: F401


def main() -> None:
    atheris.Setup(sys.argv, harness.check_api)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
