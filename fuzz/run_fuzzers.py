"""Run the Atheris fuzz targets, each for a fixed time budget, inside the isolated fuzz container.

    python fuzz/run_fuzzers.py --seconds 60 --artifacts /artifacts

Every target runs in its own process with libFuzzer limits on top of the container's limits: a per-input timeout (a hang is a
finding), an RSS cap, a maximum input size and a total time budget. A crash, hang or invariant violation writes the offending
input to the artifacts directory and makes this script exit non-zero. Seed inputs are generated from the sample-document
builders at start-up, so no binary files live in the repository.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import harness

HERE = Path(__file__).resolve().parent
TARGETS = {"parsers": "fuzz_parsers.py", "upload": "fuzz_upload.py", "api": "fuzz_api.py"}


def seed_corpora(root: Path) -> None:
    seeds = harness.seed_documents()
    harness.write_parser_corpus(root / "parsers", seeds)
    (root / "upload").mkdir(parents=True, exist_ok=True)
    for i, name in enumerate(sorted(seeds)):
        (root / "upload" / f"seed-{name}").write_bytes(harness.encode_upload_seed(i))
    (root / "api").mkdir(parents=True, exist_ok=True)
    for i in range(8):  # a few distinct starting points; libFuzzer grows the corpus from coverage
        (root / "api" / f"seed-{i}").write_bytes(bytes([i * 13 % 256, i, 0, 1, i * 7 % 256, 2, 0, i]))


NOISE = re.compile(r"^#\d+\s+(NEW|REDUCE)\b")  # libFuzzer prints one line per new coverage edge: thousands per target


def run_target(cmd: list[str], budget_seconds: int) -> int:
    """Run one fuzzer, forwarding its output minus the per-edge noise (counted, not printed). A crash report is never filtered."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")  # noqa: S603 (fixed argv, no shell)
    deadline, hidden = time.monotonic() + budget_seconds, 0
    assert proc.stdout is not None
    for line in proc.stdout:
        if NOISE.match(line):
            hidden += 1
        else:
            print(line, end="", flush=True)
        if time.monotonic() > deadline:  # the fuzzer should stop itself; this is the hard backstop
            proc.kill()
            print("hard time limit reached, fuzzer killed", flush=True)
            return 124
    proc.wait()
    print(f"({hidden} 'new coverage' lines not shown)", flush=True)
    return proc.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=int, default=60, help="time budget per target (default 60, max 900)")
    ap.add_argument("--artifacts", type=Path, default=Path("/artifacts"), help="where crashing inputs are written")
    ap.add_argument("--targets", nargs="+", choices=sorted(TARGETS), default=sorted(TARGETS))
    args = ap.parse_args()
    if not 1 <= args.seconds <= 900:
        sys.exit("--seconds must be between 1 and 900")
    args.artifacts.mkdir(parents=True, exist_ok=True)
    corpora = Path(tempfile.mkdtemp(prefix="corpus-"))
    seed_corpora(corpora)

    failed = []
    for name in args.targets:
        print(f"\n===== fuzzing {name} for {args.seconds}s =====", flush=True)
        cmd = [
            sys.executable, str(HERE / TARGETS[name]), str(corpora / name),
            f"-max_total_time={args.seconds}", "-timeout=30", "-rss_limit_mb=1500", "-max_len=262144",
            f"-artifact_prefix={args.artifacts}/{name}-", "-print_final_stats=1",
        ]
        rc = run_target(cmd, args.seconds + 180)
        print(f"===== {name}: exit code {rc} =====", flush=True)
        if rc != 0:
            failed.append(name)

    found = sorted(p.name for p in args.artifacts.iterdir()) if args.artifacts.exists() else []
    if failed or found:
        print(f"\nFINDINGS in: {failed or 'see artifacts'}; artifacts: {found}", flush=True)
        return 1
    print("\nNo crashes, hangs or invariant violations.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
