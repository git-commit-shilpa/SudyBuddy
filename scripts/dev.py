"""Start the API (port 8000) and the Vite dev server (port 5173) together. Ctrl+C stops both."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _stop_tree(p: subprocess.Popen) -> None:
    """Stop a process and its children. On Windows terminate() alone leaves uvicorn's reload worker
    and npm's node child running (and holding the port), so kill the whole tree."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, check=False)  # noqa: S603, S607
    else:
        p.terminate()


def main() -> int:
    npm = shutil.which("npm") or "npm"
    procs = [
        subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", "uvicorn", "app.main:app", "--reload", "--host", "127.0.0.1", "--port", "8000"],
            cwd=ROOT / "backend"),
        subprocess.Popen([npm, "run", "dev"], cwd=ROOT / "frontend"),  # noqa: S603
    ]
    print("\nStudyBuddy:  http://localhost:5173   (API docs: http://127.0.0.1:8000/docs)\n")
    try:
        return max(p.wait() for p in procs)
    except KeyboardInterrupt:
        return 0
    finally:
        for p in procs:
            if p.poll() is None:
                _stop_tree(p)


if __name__ == "__main__":
    sys.exit(main())
