# Contributing to StudyBuddy

Thanks for your interest in StudyBuddy, a local-first study app (React/Vite/TypeScript/Tailwind front end, FastAPI + SQLite back end,
a local Ollama model). It is maintained by one person on a best-effort basis, so replies can take a few days. This document says how to get
the code, report problems, and submit changes that can be merged.

By contributing you agree that your contribution is licensed under the project's [MIT License](LICENSE).

## Contents

1. [Get and install StudyBuddy](#get-and-install-studybuddy)
2. [Report a bug or request an enhancement](#report-a-bug-or-request-an-enhancement)
3. [Report a security vulnerability (privately)](#report-a-security-vulnerability-privately)
4. [Fork and submit a pull request](#fork-and-submit-a-pull-request)
5. [Coding standards](#coding-standards)
6. [Dependency management](#dependency-management)
7. [Testing and regression checks](#testing-and-regression-checks)
8. [Merge requirements: the 11 status checks and CodeQL](#merge-requirements-the-11-status-checks-and-codeql)
9. [What makes an acceptable contribution](#what-makes-an-acceptable-contribution)
10. [Pinning and security requirements](#pinning-and-security-requirements)
11. [Documentation expectations](#documentation-expectations)

## Get and install StudyBuddy

StudyBuddy is not published as a package or release yet; you obtain it from source:

```powershell
git clone https://github.com/git-commit-shilpa/SudyBuddy.git
cd SudyBuddy
```

Windows is the first-class target (PowerShell). Install [Ollama](https://ollama.com/download) and [Pixi](https://pixi.sh)
(`winget install prefix-dev.pixi`), then:

```powershell
.\setup.ps1      # installs dependencies, creates .env, pulls the default model qwen2.5:3b
.\run.ps1        # API on 127.0.0.1:8000, UI on localhost:5173
```

Pixi is the supported way to get the exact, locked environment (`pixi.lock`). `.\setup.ps1 -NoPixi` (a local `.venv` plus `npm`) exists as a
convenience only. A Docker option (`docker compose up --build`) is described in the [README](README.md). The README also lists memory
requirements (8 GB RAM recommended) and the common tasks.

## Report a bug or request an enhancement

Use [GitHub Issues](https://github.com/git-commit-shilpa/SudyBuddy/issues). Search existing issues first. There are no issue templates yet, so please include:

* **Bug:** what you did, what you expected, what happened (error text or a screenshot), your Windows/OS version, how you run it (Pixi, `-NoPixi`, Docker),
  the model in use, and the commit (`git rev-parse --short HEAD`). Do not attach real personal documents; a small synthetic file that reproduces the problem is ideal.
* **Enhancement:** the problem you want solved (not only the solution), who benefits, and any alternatives you considered. For anything large, open an issue
  and agree on the approach *before* writing code, so your time is not wasted.

**Security problems must not go in public issues** (see the next section).

## Report a security vulnerability (privately)

Do **not** open a public issue, pull request or discussion for a vulnerability. Use GitHub private vulnerability reporting:
<https://github.com/git-commit-shilpa/SudyBuddy/security/advisories/new> (Security tab > **Report a vulnerability**).

[SECURITY.md](SECURITY.md) has the full policy: supported versions, what to include, response targets, scope and coordinated disclosure.

## Fork and submit a pull request

1. **Fork** the repository on GitHub, then clone your fork and add the upstream remote:
   ```powershell
   git clone https://github.com/<you>/SudyBuddy.git
   cd SudyBuddy
   git remote add upstream https://github.com/git-commit-shilpa/SudyBuddy.git
   ```
2. **Branch from the latest `main`** (`git fetch upstream; git switch -c my-change upstream/main`). `main` is protected: nobody pushes to it directly; all changes arrive by pull request.
3. Make **one focused change** per pull request (unrelated fixes, refactors and dependency bumps belong in separate PRs).
4. Run the [checks below](#testing-and-regression-checks) locally. Add or update tests and docs with the change.
5. Push to your fork and **open a pull request against `main`**. Fill in the [pull request template](.github/pull_request_template.md): what and why, and the checklist.
6. Maintainer review is welcome and is how most changes are discussed, but **an independent human review is not a mandatory merge condition**
   (the ruleset requires 0 approving reviews; the project has a single maintainer). What *is* mandatory is that all required checks pass and review
   conversations are resolved. A change can be merged by the maintainer once those conditions are met; do not rely on a review to catch problems that the
   checks and your own testing should.
7. Keep your branch up to date with `main`: the ruleset requires branches to be up to date before merging, so you may be asked to merge or rebase `main` and
   wait for a fresh run of the checks.

A first-time contributor's workflows may need the maintainer to approve the run before CI starts.

## Coding standards

### Python (backend, `backend/`, `scripts/`, `fuzz/`)

* Python 3.12 (`requires-python` and Pixi use 3.12.x). Type hints on public functions; follow the style of the surrounding code.
* **Ruff is the linter and import sorter** and must pass with no new warnings: `pixi run lint-backend` (`python -m ruff check .` in `backend/`).
  The configuration is in `backend/pyproject.toml`: line length 120, rules `E, F, I, B, UP, S` (pyflakes, pycodestyle, isort, bugbear, pyupgrade, bandit-style security).
  Do not silence a rule with a blanket ignore; a targeted `# noqa: <rule>` needs a one-line reason.
* Validate all input with Pydantic; use the ORM (parameterised SQL); never build SQL, paths or shell commands from user input.
* All model access goes through `ai/client.py` (`get_llm`). Tests use `FakeLLM`/`set_llm_override` and must never call a real Ollama.
* **Grounding is the core invariant.** Generated items must cite real units (page/slide/section) of the uploaded files. Keep the validators in
  `backend/app/services/generation.py` and `backend/app/ai/grounding.py` strict; when the model cannot produce enough valid items, return fewer plus a warning, never pad or invent.
* Schema changes need an Alembic migration in `backend/app/migrations`; `tests/test_migrations.py` fails if models and migrations drift.

### TypeScript (frontend, `frontend/`)

* React function components and hooks, TypeScript with `"strict": true` (plus `noUnusedLocals` and `noUnusedParameters`). Avoid `any`.
* **ESLint must pass**: `pixi run lint-frontend` (`npm run lint`). The configuration (`frontend/eslint.config.js`) uses ESLint recommended, typescript-eslint recommended and the React Hooks rules.
* **Type-checking must pass**: `pixi run typecheck-frontend` (`npm run typecheck`, i.e. `tsc -b --noEmit`). `npm run build` also runs `tsc -b`.
* Render Markdown without raw HTML (`react-markdown` with `skipHtml`); never use `dangerouslySetInnerHTML` on user, uploaded or generated content.
* **No outbound network calls** except to the local API and Ollama: no CDN fonts or scripts. The Content-Security-Policy is `default-src 'self'`.
* Windows must keep working: do not add bash-only scripts or POSIX-only paths to committed code.

## Dependency management

* **Python dependencies are declared only in `backend/pyproject.toml`**, each with a lower *and* an upper bound. Never add them to `pixi.toml`
  (Pixi installs the backend as an editable package). After a change run `pixi lock` (or `pixi install`) and **commit `pixi.lock`**, then regenerate the hashed
  Docker requirements: `pixi run export-requirements` (writes `docker/runtime-requirements.txt`).
* **JavaScript dependencies** live in `frontend/package.json`; **commit `frontend/package-lock.json`** with any change (CI uses `npm ci`).
* Then run `pixi run check-sync`, which fails if manifests, lock files and the generated requirements disagree.
* When installing the backend with pip, always use `-e backend[dev]`. Plain `pip install backend[dev]` fetches an unrelated PyPI package called "backend".
* Dependency upgrades are their own pull request. Major upgrades (for example vite, vitest, react-router, Python minor versions) need a full test and build run and a note on compatibility.
* Dependabot opens weekly PRs. Dependabot PRs that change only manifests or lock files do not get the three CodeQL `Analyze` checks and therefore cannot satisfy the ruleset;
  the maintainer applies the reviewed, identical change in a normal PR. See [docs/SECURITY_SETTINGS.md](docs/SECURITY_SETTINGS.md) and [docs/DEPENDENCY_UPDATES.md](docs/DEPENDENCY_UPDATES.md).
* The Python base image used by `Dockerfile` and `fuzz/Dockerfile` must be the same minor version as Pixi (`backend/tests/test_python_version_lockstep.py` enforces this).

## Testing and regression checks

Run these from the repository root before opening a PR (each is what CI runs):

| Check | Command |
|---|---|
| Backend tests | `pixi run test-backend` |
| Frontend tests | `pixi run test-frontend` |
| Lint (Ruff + ESLint) | `pixi run lint` |
| Frontend type-check | `pixi run typecheck-frontend` |
| Production build | `pixi run build` |
| Manifests, locks and generated requirements in sync | `pixi run check-sync` |
| Security audit (pip-audit, npm audit, Bandit) | `pixi run audit` |

* **New behaviour needs tests; a bug fix needs a regression test that fails without the fix.** Backend tests are in `backend/tests`, frontend tests sit beside the code
  (`*.test.tsx`).
* Tests must be deterministic and offline: use the fakes, never a real Ollama, and never real personal files.
* Changes to parsing, upload handling or the API should also keep the fuzzing targets working (`backend/tests/test_fuzz_harness.py`; see [fuzz/README.md](fuzz/README.md)).
  Fuzzing runs on a schedule and on manual dispatch in an isolated container; do not weaken its resource limits or network isolation.
* `pixi run e2e-live` exercises the real model; it is slow, needs Ollama, and is optional for contributors. Do not run it while the dev servers are running.

## Merge requirements: the 11 status checks and CodeQL

`main` is protected by the **Main Branch Ruleset** (no bypass actors). To be merged, a pull request must:

* come from a pull request (no direct pushes; force pushes and deletion of `main` are blocked);
* have **all 11 required status checks passing**, on a branch that is **up to date with `main`**:

  | # | Check | What it covers |
  |---|---|---|
  | 1 | `backend (ubuntu-latest)` | Backend tests and Ruff on Linux |
  | 2 | `backend (windows-latest)` | Backend tests and Ruff on Windows |
  | 3 | `frontend` | ESLint, type-check, tests, build |
  | 4 | `dependency-sync` | `pixi.lock`, `package-lock.json`, hashed requirements agree with the manifests |
  | 5 | `docker` | The runtime image builds |
  | 6 | `audit` | pip-audit, `npm audit --audit-level=high`, Bandit |
  | 7 | `image-scan` | Trivy scan of the image (HIGH/CRITICAL with a fix available) |
  | 8 | `dependency-review` | Fails a PR that introduces a known-vulnerable dependency |
  | 9 | `Analyze (actions)` | CodeQL |
  | 10 | `Analyze (javascript-typescript)` | CodeQL |
  | 11 | `Analyze (python)` | CodeQL |

* pass the **CodeQL code-scanning rule**: the ruleset blocks a PR that introduces a new CodeQL alert of high or higher security severity (or any error-level alert).
  CodeQL runs through GitHub's *default setup*, which GitHub manages; do not add a competing CodeQL workflow;
* have all review conversations resolved.

The ruleset requires **0 approving reviews**. A review is welcome but is not a merge requirement. Do not try to get around any of this
(no admin override, no disabling or skipping checks, no editing a check to make it pass). If a check fails for a reason you believe is wrong,
say so in the PR instead.

## What makes an acceptable contribution

* It solves a real problem or adds a feature that fits the project's purpose (a private, local, grounded study companion), and is discussed in an issue first when it is not small.
* It is small and focused, with a clear description of what and why.
* It keeps the project's invariants: grounded output, local-only operation, no accounts, no telemetry, no new outbound network calls.
* It comes with tests and documentation, and all required checks pass.
* It contains no secrets, no `.env`, nothing from `data/`, no uploaded or personal documents, and no large binaries (test files are generated by code).
* You wrote it, or you have the right to submit it under the MIT License. Do not paste code from sources with incompatible licenses.
* It is kind and constructive: be respectful in issues and reviews.

Contributions are likely to be declined if they weaken a security control, add a dependency without a clear need, mix unrelated changes, or cannot be tested.

## Pinning and security requirements

* **GitHub Actions** are referenced by full 40-character commit SHA with the version in a trailing comment, and every workflow sets least-privilege `permissions`.
* **Docker base images** are pinned by `@sha256:` digest. The runtime and fuzz images use the same Python minor version.
* **Python packages in the images** are installed from `docker/runtime-requirements.txt` with `pip install --require-hashes`. This file is **generated**
  from `pixi.lock` by `pixi run export-requirements`; never edit it by hand. The fuzz image additionally uses the hash-pinned `fuzz/requirements.txt` (Atheris).
* **npm** installs use the committed `package-lock.json` (`npm ci`). Pixi's `pixi.lock` is the single source of truth for the Python environment.
* Do not add dependencies, actions or images without pinning them the same way, and do not remove a pin to make an update easier.
* Never commit credentials. Never expose stack traces, internal paths or other internals in API responses. Treat uploaded files and model output as untrusted input.
* Do not suppress or dismiss a security finding to get a PR through; fix it, or explain it in the PR for the maintainer to decide.
* Security-relevant configuration is described in [docs/SECURITY_SETTINGS.md](docs/SECURITY_SETTINGS.md); how vulnerabilities are handled is in [docs/INCIDENT_RESPONSE.md](docs/INCIDENT_RESPONSE.md).

## Releases

Releases use [Semantic Versioning](https://semver.org/) (see the [README](README.md#releases-and-versioning)). Every user-visible change adds a line under
`[Unreleased]` in [CHANGELOG.md](CHANGELOG.md) ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/)). To release, the maintainer opens a normal PR that
moves those lines under the new version, bumps the version in `frontend/package.json` (and its lock file), `backend/pyproject.toml`, `pixi.toml` and `backend/app/main.py`,
and adds `docs/release-notes/vX.Y.Z.md`; after the PR passes all required checks and is merged, the tag `vX.Y.Z` is created on that `main` commit and a GitHub Release is published with those notes.
Release notes must state security fixes accurately and list known remaining issues; they never claim the software is vulnerability-free.

## Documentation expectations

* Update the [README](README.md) and the relevant file in `docs/` whenever behaviour, commands, configuration, or security settings change, in the same PR.
* Document **why** as well as what for non-obvious decisions; comments should explain intent, not repeat the code.
* Statements must be accurate and verifiable. Do not claim a control, certification or guarantee the repository does not actually have.
* Keep commands Windows/PowerShell friendly and copy-pasteable. Use relative links to files in the repository.
* User-visible changes should say what a user will notice; new settings belong in `.env.example` with their defaults.
