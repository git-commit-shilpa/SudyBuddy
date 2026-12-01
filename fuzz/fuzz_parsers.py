"""Atheris (coverage-guided libFuzzer) target: PDF / PPTX / DOCX parsing.

Run only inside the isolated container (see fuzz/README.md):  python fuzz/fuzz_parsers.py <corpus-dir> -max_total_time=60
The parsing libraries are instrumented so libFuzzer can steer mutations toward new code paths.
"""

import sys

import atheris
import harness

harness.configure_environment()
harness.quiet_logging()

with atheris.instrument_imports():
    import docx  # noqa: F401
    import pptx  # noqa: F401
    import pypdf  # noqa: F401
    from app.ingestion import parsers  # noqa: F401


def main() -> None:
    atheris.Setup(sys.argv, harness.check_parse)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
