# StudyBuddy — your intelligent study companion

Create courses, upload **PDF, PowerPoint and Word** files, and let a **local** AI (Ollama) turn them into:

| Feature | What you get |
|---|---|
| 📝 **Notes** | Complete page-by-page / slide-by-slide notes — every fact, number and term, including what is in images, diagrams and videos — each tagged with its source |
| ❓ **Quizzes** | 3–50 questions, easy/medium/hard, single-select, multiple-select and true/false, with explanations |
| 🃏 **Flashcards** | Flip cards with spaced-repetition (Leitner boxes) and "due today" tracking |
| 📅 **Revision plan** | Day-by-day plan from your exam date, daily hours and material size (study → review → practice) |

Everything is saved — reopen it any time without regenerating. Everything runs on your computer: no accounts, no cloud, no cost.

**Grounded by design.** The model only sees text from your files. Each item must cite the page/slide it came from; the backend rejects items whose citation doesn't exist or whose content doesn't match that page/slide, and gives you *fewer* items (with a warning) instead of invented ones.

## Quick start (Windows)

1. Install [Ollama](https://ollama.com/download) and [Pixi](https://pixi.sh) (`winget install prefix-dev.pixi`). For images and video also run `ollama pull qwen2.5vl:3b` (the vision model, ~3 GB).
2. In PowerShell, in this folder:
   ```powershell
   .\setup.ps1          # installs dependencies, creates .env, pulls the default model qwen2.5:3b
   .\run.ps1            # starts API (127.0.0.1:8000) and UI (localhost:5173)
   ```
3. Open **http://localhost:5173**.

No Pixi? `.\setup.ps1 -NoPixi` uses a local `.venv` + `npm` instead (needs Python 3.12+ and Node 20.19+). Pixi is the supported path; the fallback is a convenience.
You may need `Set-ExecutionPolicy -Scope Process Bypass` to run the scripts.

### Memory (RAM)
Local models are memory-hungry: the text model (~2 GB) and the vision model for images (~3 GB) are never kept in RAM together — StudyBuddy unloads the one it isn't using, and frees Whisper after each file. Even so, **8 GB RAM is recommended**. On a 6 GB machine, close the browser tabs you don't need, and don't run `pixi run e2e-live` (or other heavy jobs) while the dev servers are running, or Windows can run out of memory and a server may crash with `MemoryError` while starting.

### Choosing a model
Default is **`qwen2.5:3b`** (≈2 GB, fine on 8 GB RAM, ~1–3 min per quiz on a laptop CPU). Open **Settings** in the app to switch between any model you've installed locally (`ollama pull <name>`). Larger models write better content but are slower.

### Docker (optional)
```powershell
docker compose up --build        # UI + API on http://127.0.0.1:8000, talks to Ollama on your host
```

## Contributing, support and policies

* **Contribute:** [CONTRIBUTING.md](CONTRIBUTING.md) (how to fork, code standards, checks, and what a PR needs to be merged).
* **Bugs and enhancement requests:** [GitHub Issues](https://github.com/git-commit-shilpa/SudyBuddy/issues).
* **Security vulnerabilities:** report privately as described in [SECURITY.md](SECURITY.md); please do not open a public issue.
* **License:** [MIT](LICENSE).

## Releases and versioning

* **Releases:** [GitHub Releases](https://github.com/git-commit-shilpa/SudyBuddy/releases) (latest: **v0.1.0**). Each release has human-written notes (features, security fixes, known limitations) in
  [docs/release-notes](docs/release-notes/), and every change is summarised in [CHANGELOG.md](CHANGELOG.md) ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format).
* **Versioning:** [Semantic Versioning](https://semver.org/) `MAJOR.MINOR.PATCH`. While the major version is 0, the API and the data format may change in any minor release.
  After 1.0.0: breaking changes bump MAJOR, backwards-compatible features bump MINOR, and fixes (including security fixes) bump PATCH.
* **Tags:** each release is a git tag `vX.Y.Z` on a commit of `main` that passed all required checks. The version is kept identical in `frontend/package.json`,
  `backend/pyproject.toml`, `pixi.toml` and the FastAPI app (`backend/app/main.py`); change all four together in the release PR.
* **Get a release:** `git clone https://github.com/git-commit-shilpa/SudyBuddy.git` then `git checkout v0.1.0` (no packaged download yet), then follow the Quick start.

## Common tasks

| Task | Command |
|---|---|
| Run everything | `pixi run dev` |
| All tests | `pixi run test` (backend pytest + frontend vitest) |
| Lint / types | `pixi run lint`, `pixi run typecheck-frontend` |
| Production build | `pixi run build` (then the API serves the UI on :8000) |
| Security audit | `pixi run audit` (pip-audit, npm audit, bandit, sync check) |
| Manifests ↔ lock files in sync? | `pixi run check-sync` |
| Test with the **real** model | `pixi run e2e-live` (needs Ollama; writes `data/e2e-live-report.json`) |
| Dependency audit in Claude Code | `/dependabot` (read-only; see below) |
| New database migration | edit `backend/app/models`, then `cd backend && pixi run python -m alembic revision --autogenerate -m "what changed"` (review the file!) |

Without Pixi, replace `pixi run X` with the commands in `pixi.toml` (e.g. `.venv\Scripts\python.exe -m pytest` inside `backend/`).

## What StudyBuddy can and can't read

* ✅ **Text**: PDFs, slide text + speaker notes in PPTX, paragraphs and tables in DOCX.
* ✅ **Images** (OCR): pictures in slides, PDFs and Word files, and fully scanned PDFs, are read by a local Ollama *vision* model (default `qwen2.5vl:3b`, changeable in Settings). It transcribes text and describes charts, tables and diagrams. Decorative, tiny or repeated images (logos) are skipped.
* ✅ **Videos and audio embedded in PowerPoint slides**: speech is transcribed locally with Whisper, and frames (about one every 10 s, scene changes only) are read by the vision model. Everything is attached to its own slide, so references stay exact (e.g. *Slide 4*).
* ⚠️ **Not supported / imperfect**: videos inside PDF or Word files; linked (not embedded) videos; videos over 45 minutes; handwriting, tiny text and complex diagrams may be misread; charts drawn as vector shapes. Each upload lists what was and wasn't read, "View text" shows exactly what was extracted, and **Read again** re-runs the reading (e.g. after installing a vision model).
* Reading images/video happens in the background after upload and can take minutes (progress is shown). The Whisper speech model (~150 MB) is downloaded **once** from Hugging Face the first time a video is processed — the only time StudyBuddy goes online.
* **References**: PDF → *Page N*; PowerPoint → *Slide N*; Word has no fixed pages, so it is split at headings (or into equal chunks when there are none) and cited as *Section N*. The "View text" button shows exactly what was extracted.
* Password-protected PDFs, corrupt files, spoofed extensions and zip bombs are rejected with a clear message. Limit: 50 MB per file.
* Small local models can still make mistakes. Grounding checks are lenient keyword-overlap checks, not a proof of correctness — verify important facts.
* Not enough text in your selection (< ~150 characters)? Generation is refused rather than padded with invention.

## Database & migrations

SQLite lives in `data/studybuddy.db`. The schema is managed with **Alembic** (`backend/app/migrations`) and upgraded automatically on start-up.
* Databases created before migrations existed are *adopted* (stamped at the baseline) with all data untouched.
* Before any upgrade of an existing file database, a copy is saved next to it as `studybuddy.db.bak-<timestamp>`.
* A test fails if the models and migrations drift apart, so a model change always needs a migration.

## Architecture

```
React + Vite + Tailwind (5173) ──/api──▶ FastAPI (8000) ──▶ SQLite (data/studybuddy.db)
                                              │──▶ data/uploads/<course>/<uuid>.<ext>
                                              └──▶ Ollama (11434)  — structured JSON output
```
* `backend/app/ingestion` – parsers → numbered units (page/slide/section) · `ai/` – Ollama client, prompts, grounding checks · `services/generation.py` – background jobs · `scheduler/planner.py` – deterministic revision planner (no LLM) · `routers/` – REST API (OpenAPI at `/docs`).
* `frontend/src/pages` – Dashboard, Course (Materials / Notes / Quizzes / Flashcards / Plan tabs), quiz player, flashcard study, plan checklist, Settings.
* Generation runs as a background job (progress polling + cancel). Jobs interrupted by a restart are marked failed.

## Dependency management

* **Python**: declared once in `backend/pyproject.toml` (every dependency has a lower *and* upper bound). `pixi.toml` installs it as an editable package, so `pixi.lock` pins the exact tree. After changing any dependency: `pixi install`, then commit `pixi.lock`.
* **JavaScript**: `frontend/package.json` + `package-lock.json` (`npm ci` in CI).
* **Kept in sync** by `scripts/check_deps_sync.py` (run in CI `dependency-sync` job, plus `pixi install --locked` / `npm ci`).
* **Dependabot** (`.github/dependabot.yml`) opens weekly PRs for pip, npm, GitHub Actions and Docker. It has no native Pixi support, so after merging a Python bump run `pixi install` and commit `pixi.lock`.
* **`/dependabot` Claude Code skill** (`.claude/skills/dependabot`): detects vulnerable packages, compares declared vs locked vs installed versions, recommends exact fixes and verifies remediation — **without modifying any file**. Backed by `scripts/dependency_report.py`.

## Security

Local-only by default (binds `127.0.0.1`, CORS limited to the dev origin) · uploads: extension + magic-byte check, size limit, zip-bomb guard, server-generated filenames · all input validated (Pydantic) · ORM-parameterised SQL · Markdown rendered without raw HTML · CSP + security headers · prompt-injection resistant prompts (source text treated as data, output validated against schema and source) · no secrets required · CI: pip-audit, npm audit, bandit, CodeQL, Trivy, Dependabot · Docker: non-root, read-only filesystem, dropped capabilities.
There is **no login**: anyone who can reach the port can use the app, so don't expose it to a network.

## Project layout
```
backend/   FastAPI app, tests          frontend/  React app, tests        scripts/  dev, audit, sync, live e2e
.github/   CI, security, Dependabot    .claude/   project skills (/dependabot)
setup.ps1 · run.ps1 · pixi.toml · Dockerfile · docker-compose.yml
```
