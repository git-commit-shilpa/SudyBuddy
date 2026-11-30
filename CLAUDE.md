# StudyBuddy — notes for Claude Code

Local study app: React/Vite/TS/Tailwind frontend, FastAPI + SQLite backend, Ollama for AI, Pixi for env management. Windows is a first-class target (PowerShell; avoid bash-only scripts and POSIX paths in committed code).

## Commands (run from repo root)
- Backend tests: `cd backend && python -m pytest` · lint: `python -m ruff check .`
- Frontend: `cd frontend && npm test | npm run lint | npm run typecheck | npm run build`
- Everything via Pixi: `pixi run test`, `pixi run lint`, `pixi run check-sync`, `pixi run audit`
- Real-model test: `pixi run e2e-live` (needs Ollama + `qwen2.5:3b`; slow, ~6 min)

## Rules that matter
- **Grounding is the core invariant.** Generated items must cite real units (page/slide/section) of the uploaded files. Keep the validators in `backend/app/services/generation.py` and `ai/grounding.py` strict; when the model can't produce enough valid items, return fewer + a warning — never pad or invent.
- Don't trust model flags (e.g. `enough_content`); small models set them unreliably. Validate content instead.
- LLM access goes through `ai/client.py` (`get_llm`). Tests use `FakeLLM`/`set_llm_override`; never call real Ollama from unit tests.
- Python deps live **only** in `backend/pyproject.toml` (with upper bounds). Never add them to `pixi.toml`. Commit `pixi.lock` and `package-lock.json` with any dependency change, then run `pixi run check-sync`.
- When installing the backend with pip, always use `-e backend[dev]` (editable path). Plain `pip install backend[dev]` fetches an unrelated PyPI package called "backend".
- `/dependabot` skill is read-only: never edit manifests/locks or install packages while it runs.
- No outbound network calls except to Ollama (no CDN fonts/scripts — CSP is `default-src 'self'`).
- Don't commit, push or merge without the user's explicit approval. Never commit `.env` or `data/`.
- Dependency upgrades that are majors (vite, vitest, react-router) need a full test + build run before finishing.
- Schema changes need an Alembic migration (`backend/app/migrations`); `tests/test_migrations.py` fails if models and migrations drift. Migrations run automatically at start-up and back up the DB file first.
- On Windows, kill dev servers as a process tree (`taskkill /T /F`); `uvicorn --reload` workers survive a plain kill and keep port 8000.
- Run everything through `pixi run ...` — the Pixi environment (not a hand-made .venv) is what `pixi.lock` guarantees.
- Images/videos: extraction is in `ingestion/media.py`, reading is a background job in `services/media_processing.py`; what's read is stored per page/slide in `Unit.media_text` and appended via `Unit.full_text` — always use `full_text` (not `text`) when feeding generation, so citations stay exact.
- This machine has ~6 GB RAM: keep only one Ollama model loaded (`free_memory`), never run `pixi run e2e-live` while dev servers are up, and never write `
` escapes via the Bash heredoc tool — use Write/Edit for code with backslashes.
- Notes must be complete: `gen_notes` chunks long pages and runs a coverage pass (`uncovered`) that re-asks for missed sentences/numbers; keep that behaviour.
