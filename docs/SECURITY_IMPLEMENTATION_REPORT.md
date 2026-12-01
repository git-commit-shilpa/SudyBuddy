# StudyBuddy security implementation report

Date: 2026-11-30 · Repository: `git-commit-shilpa/SudyBuddy` · Assessed branch: `main` @ `02e9922`

Reference: [Security should not wait for scale](https://datajourneyhq.com/blog/security-should-not-wait-for-scale/).
The list of practices the blog covers was verified by the repository owner and is used as given here; this report does
not restate the blog's text.

> **Scope of claims.** Every configured scan passes on `main`, but that does **not** mean the repository is free of
> vulnerabilities. No CodeQL alert is open, but 5 Scorecard findings are, and the merge gate skips vulnerabilities that have
> no vendor fix yet (53 HIGH in the base image today). See *Remaining limitations* and sections 4 and 6.

## 1. Mapping to the blog's practices

| # | Practice (blog) | Implementation | Status |
|---|---|---|---|
| 1 | CodeQL | GitHub **default setup** (python, javascript-typescript, actions). The duplicate advanced `codeql` job in `security.yml` was removed (GitHub rejects its uploads while default setup is on). | ✅ running; **0 open**. The one alert (`py/stack-trace-exposure`) was fixed in #36 and GitHub marks it `fixed`, not dismissed |
| 2 | Dependabot alerts | Alerts + security updates enabled; `.github/dependabot.yml` covers pip, npm, github-actions, docker. Dashboard reads the open count. | ✅ **0 open** |
| 3 | Secret scanning | Secret scanning and push protection enabled. Dashboard reports the count only; the script never reads the secret value. | ✅ **0 open** |
| 4 | GitHub Actions | Workflows: CI, Security, SBOM, Security dashboard, Scorecard, Dependency review. Repository allowlist is "selected actions". | ✅ all green on `main` |
| 5 | Public security policy / vulnerability reporting | `SECURITY.md` (added by the owner, not modified here). | ✅ present; Scorecard rates it 4/10 and its content was not reviewed here |
| 6 | CODEOWNERS | `.github/CODEOWNERS` (added by the owner). | ✅ present; code-owner review is **not** enforced by the ruleset, so it is advisory |
| 7 | CycloneDX SBOM | `sbom.yml` + `scripts/sbom.py` (`pixi run sbom`): CycloneDX 1.6 JSON for the Pixi-managed Python env (85 components) and the npm lockfile (390, as of `main` @ `7a84717`), schema-validated, uploaded as artifact `sbom-cyclonedx`. | ✅ |
| 8 | OpenSSF Scorecard | `scorecard.yml` (weekly + on push), results go to code scanning. | ✅ running; **5 open findings** (26 at the start of the Scorecard work; section 9) |
| 9 | Least-privilege `GITHUB_TOKEN` at workflow and job level | See section 3. Repository default is read-only. | ✅ with one justified write scope |
| 10 | Dependency review | `dependency-review.yml` on PRs to `main`. | ✅ runs; fails a PR that adds a known-vulnerable dependency (action default `fail-on-severity: low`), but the ruleset does not require the check, so it does not block a merge |
| 11 | Incident response planning | `docs/INCIDENT_RESPONSE.md` (added by the owner). | ✅ present; content not reviewed here |
| 12 | Shared security dashboards | `security-dashboard.yml` + `scripts/security_dashboard.py`: job summary + `security-dashboard` artifact; counts only; unavailable metrics marked, never zero. Docs: `docs/SECURITY_DASHBOARD.md`. | ✅ verified from `main` |

## 2. Additional practices (NOT stated as blog requirements)

| Practice | Detail |
|---|---|
| Trivy container image scan | Merge gate: `aquasecurity/trivy-action` v0.36.0 pinned to full SHA `ed142fd0…`, `HIGH,CRITICAL`, `exit-code: 1`, `ignore-unfixed: true`. Plus a **weekly report-only scan** (`trivy-weekly.yml`: all severities, `ignore-unfixed: false`, never fails) whose counts the dashboard shows (section 6). |
| Action SHA pinning | **Every** `uses:` in every workflow is a full commit SHA with the version in a comment, each checked against the official repository (table in `SECURITY_SETTINGS.md`). Docker base images are pinned by digest. Dependabot keeps both current. |
| Branch protection (ruleset "Main Branch Ruleset", active, no bypass actors) | Pull request required (0 approvals, review threads must be resolved), no deletion, no force-push, **11 required status checks** with "branch must be up to date", and a **code-scanning rule** (CodeQL, security alerts High or higher, alerts at Errors). Configured by the owner and verified end to end (section 8). |
| Dependency audits | pip-audit, `npm audit --audit-level=high`, Bandit in the `Security` workflow (unchanged). |
| Image patch + CI guard | `libzstd1` upgraded in the Dockerfile; CI builds with `--pull --no-cache` and fails if the installed version is older than the fix. |
| Secret exposure control | `SECURITY_ALERTS_TOKEN` is passed only to scheduled/manual runs on the default branch (PR runs execute their own copy of the code and never receive it). |
| Fuzzing | Three Atheris (libFuzzer, coverage-guided) targets in `fuzz/`: document parsing, the upload endpoint, and every JSON API route (bodies generated from the OpenAPI schema), with security invariants (clean 4xx, never a 5xx, no stack trace or server path, no path traversal via filenames, only `IngestionError` from parsers). Weekly and on relevant PRs in an isolated container: no network, 2 GB RAM, 2 CPUs, 512 processes, read-only root, no capabilities, non-root, no secrets, 25-minute job timeout, per-input and total time limits (`fuzz.yml`). Not a required check. Seeds are generated, no binaries are committed. Recognised by Scorecard through `import atheris`. See `fuzz/README.md`. |
| Hash-pinned installs | Every `pip install` in the Dockerfiles and workflows is `--require-hashes` or runs in the locked Pixi environment; `docker/runtime-requirements.txt` is generated from `pixi.lock` and checked by `check-sync` (section 9). |
| Security policy | `SECURITY.md` rewritten: supported versions (latest `main`), the private vulnerability reporting link, one-maintainer response targets (7 / 14 days; fixes in 30 / 60 / 90 days by severity), a 90-day coordinated-disclosure window, scope and good-faith terms. No email address is published. |
| Dependabot configuration | Version updates grouped (React; ESLint tooling; GitHub Actions; Python and npm minor/patch), 3-day cooldown (14 days for majors). `av` (PyAV) major-version updates are ignored because PyAV 19 breaks `faster-whisper`; `pyproject.toml` also caps `av<18`. Security alerts are not configured in this file and still come from the advisory database. See `docs/DEPENDENCY_UPDATES.md`. |
| Real audio decode tests | `backend/tests/test_audio_pipeline.py` runs faster-whisper's real decoder (PyAV) on synthetic WAV/MP4 fixtures in every CI run (Ubuntu + Windows). With PyAV 19 five of six tests fail, so an incompatible upgrade is caught before merge. An opt-in live test (`STUDYBUDDY_LIVE_WHISPER=1`) runs the real Whisper model; it is not part of regular CI. |
| Lock-file consistency | `dependency-sync` (`pixi install --locked` + npm lock check) runs on every PR (it is not a *required* check, see limitation 3). Refreshing `pixi.lock` for Python PRs is a documented manual step: automating it would need a write-capable token. |

## 3. Workflow permissions (final)

| Workflow | Workflow level | Job level |
|---|---|---|
| `ci.yml` | `contents: read` | – |
| `security.yml` | `contents: read` | – (`security-events: write` removed; nothing uploads results) |
| `sbom.yml` | `contents: read` | – |
| `security-dashboard.yml` | `{}` (none) | `contents`, `actions`, `security-events`: read |
| `scorecard.yml` | `contents: read` (was `read-all`) | `security-events: write` (uploads SARIF) |
| `dependency-review.yml` | `contents: read`, `pull-requests: write` | – (write needed for the PR comment option) |

Not covered by this table: GitHub-managed dynamic workflows (CodeQL default setup, Dependabot Updates, Dependency Graph).

## 4. Vulnerabilities and findings discovered

| Finding | Severity | Resolution |
|---|---|---|
| Dependabot alert #1: `aquasecurity/trivy-action < 0.35.0` (GHSA-69fq-xp46-6x23 / CVE-2026-33634, supply-chain compromise) referenced as `0.28.0` in `security.yml` | Critical | **Fixed** by moving to v0.36.0 (SHA-pinned). Alert state: `fixed` (not dismissed). The vulnerable action never executed here: all 16 earlier `image-scan` jobs failed at action resolution, so no credential exposure or rotation was needed. |
| Trivy: `libzstd1` CVE-2026-124851 (Debian 13 base `python:3.12-slim`) | High | **Fixed**: Dockerfile upgrades `libzstd1`; CI shows installed `1.5.7+dfsg-1+deb13u1`; Trivy then reports no HIGH/CRITICAL findings. |
| Security workflow failing at startup on every run | – | Fixed: broken Trivy tag, unlisted nested action (`setup-trivy`, added to the allowlist by the owner), duplicate CodeQL job. |
| Over-broad token scopes in `security.yml` and `scorecard.yml` | – | Tightened (section 3). |
| CodeQL `py/stack-trace-exposure`: `/ai/status` and the model-setting endpoints returned `str(e)` of a caught error | Medium | **Fixed** (#36): clients get a fixed message, the detail is logged server-side; 4 regression tests (3 fail on the old code). Every message was already fixed text, so nothing sensitive leaked today; the pattern was fragile. |
| Flashcard study header counts ("due today", "mastered") stale after a review | – (functional bug) | **Fixed** (#38): review result written to the deck cache and refetched; 5 regression tests; verified through a full reload in a real browser. |
| Out-of-range ids crash the API: `GET /flashcard-decks/999999999999999999999999999999` raised `OverflowError` (Python int too large for SQLite) | Low (a generic 500, no leak) | **Found by the new API fuzzer, fixed in #54.** Every id path parameter (about 35) and the `material_ids` / `unit_from` / `unit_to` body fields are now bounded to SQLite's 64-bit range with one shared type (`app/ids.py`): out-of-range values give 422. Behaviour for in-range ids is unchanged: the same 210 in-range requests return identical statuses on the old and new code. 241 regression tests; 101 fail on the old code. |
| A crafted `.pptx` / `.docx` whose zip header claims an unsupported "version needed to extract" made the upload endpoint return 500 (`NotImplementedError: zip file version 14.8` escaped `check_zip_safety`) | Low (a generic 500, nothing leaked or stored) | **Found by the Atheris parser fuzzer in the 180 s manual run on `main` (the 60 s PR runs and 25,000 local inputs did not reach it), fixed in #58:** it is now rejected with 422 like any other malformed file. Deliberately not a broad `except Exception`, so anything else surprising still surfaces for the fuzzer. 34 regression tests (a precondition test proves each crafted file triggers the original error); 16 fail on the old code; the real crash input now returns 422. |
| Dependabot would have edited the generated `docker/runtime-requirements.txt` | – (process) | **Fixed** (#55): the hand-maintained pip pin moved to `docker/pip-bootstrap/`, which is the only pip directory Dependabot watches. |
| Base-image `pip` 25.0.1: 12 known advisories (Trivy lists 5 MEDIUM, 1 LOW) | Medium and below | **Fixed** (#41) by removing pip from the final image (owner-approved option A). Upgrading it was tried first: pip 26.3 is clean in pip-audit and OSV, but ships `pip/_vendor/bom.cdx.json`, which lists its vendored `setuptools 70.3.0`, and Trivy then reports CVE-2025-47273 (HIGH). That is very likely a false positive (the vulnerable `package_index` module is not in pip's vendored copy) and was **not suppressed**: nothing at run time needs pip, so the hash-pinned pip 26.3 is used for the build only, the build fails unless that exact version was installed, and pip and the stdlib `ensurepip` (whose bundled wheel is the vulnerable 25.0.1) are deleted afterwards. Checked: no pip import or call in the app or in any of its 52 runtime distributions. CI proves absence (`image-scan` gate) and that the container starts, reports healthy and passes `scripts/docker_smoke.py` without it. |
| Dependabot PR for PyAV 19 (`av` upper bound `<20`) | – (compatibility, not a CVE) | **Held, not merged.** `faster-whisper` 1.2.1 calls an API PyAV 19 removed, so real transcription would break while the old fake-transcriber tests stayed green. Guarded by the audio decode tests, the `av<18` cap and a Dependabot ignore for major versions. |
| `FlashcardStudy.tsx` reset state inside an effect and silenced a dependency warning with `eslint-disable` | – (code quality) | Refactored while moving to ESLint 10 (`react-hooks/set-state-in-effect`): no effect and no suppression remains; 7 behaviour tests added. |

## 5. Verification results

- Earlier phase, local regression tests on `main` @ `7a84717` (superseded by the final results below): **80 backend (pytest) passed, 2 skipped** (the opt-in live Whisper tests), **27 frontend (vitest) passed**, ruff, ESLint and `tsc` clean, `pixi run check-sync` in sync, `npm audit --audit-level=high` 0 vulnerabilities.
- Every merged PR had a fresh green run of the full check set on its final head (CI on Ubuntu + Windows, CodeQL, audit, image-scan, SBOM, dependency review, dependency-sync, docker) before merge. Security scanning thresholds and workflows were not changed by the dependency work.
- Security PRs: #20 (SBOM), #21 (dashboard), #22 (Security workflow fix, Trivy pin, libzstd1 patch).
- Dependabot PRs merged individually after rebase and fresh CI: #2, #6, #5, #1, #3, #8. Scorecard succeeded after #5 (codeql-action v4 upload).
- Replacement PRs merged in this order: #26 (audio tests), #27 (Dependabot config), #23 (pypdf 7 + pytest-cov 7 with refreshed `pixi.lock`), #24 (React 19), #25 (ESLint 10 + `FlashcardStudy` refactor). #25 kept `main`'s lockfile and resolved only the ESLint changes (a full regeneration would have bumped three unrelated transitive packages, so it was not used).
- Superseded Dependabot PRs #7, #11 (→ #23), #12, #13 (→ #24), #10 (→ #25) were closed automatically by Dependabot after the merges; a comment linking the replacement was added to each.
- **Live transcription:** with the real `faster-whisper` `tiny` model (PyAV 17.1.0), both synthetic fixtures (WAV and MP4) transcribe as "ATP is made in the Thylacoid membrane." A PPTX with the same clip embedded also produced `[00:00] ATP is made in the thylacoid membrane.` through the app's upload path.
- **Browser smoke test** (headless Microsoft Edge driven by Playwright, real backend and `qwen2.5:3b`, throw-away data directory), run on the React 19 build and again on the ESLint 10 build: 24 steps passed on each, with no console errors or warnings. It covered navigation, 404 page, course create/exam date/delete, PDF + DOCX + PPTX upload, viewing extracted text, notes generation and viewer, quiz (6 of 10 questions were kept as grounded, and the UI said so), flashcards (flip, rate, re-queue, mode switch, shuffle, completion), revision plan (create, tick a session, persisted) and a phone-width layout.
- Earlier phase, dashboard run from `main` @ `7a84717` (run 46516613099; superseded by the later run below): CodeQL 1 open (medium), Dependabot 0 open, secret scanning 0 open, Scorecard 26 open (3 high, 21 medium, 2 low), dependency review ✅, SBOM ✅. No token-format strings in the report or log (token printed as `***`).
- **Hardening phase** (each merged with fresh green checks on its final head): #36 CodeQL fix, #38 flashcard count fix, #39 pin all Actions and base images and document settings, #40 `nodejs >=22.22.2` in `pixi.toml` (jsdom 31 / jest-dom 7 engines), #28 Actions group (SHA-pinned by Dependabot after a recreate; SHAs verified), #31 jest-dom 7, #34 globals 17, #32 jsdom 31, #42 weekly Trivy report + dashboard integration.
- Final regression results on `main` @ `0b85309`: **104 backend tests passed, 2 skipped** (the opt-in live Whisper tests), **32 frontend tests passed**; ruff, ESLint, `tsc`, build, `npm audit` (0 vulnerabilities) and `pixi run check-sync` clean. CI, CodeQL, Security (audit + image-scan), SBOM, Scorecard (with `scorecard-action` 2.6.0), the dashboard and the weekly Trivy job all succeeded on that commit.
- CodeQL alert #1: state `fixed` (not dismissed), fixed 2026-11-30 23:55 UTC, right after #36 merged.
- Dashboard run from `main` @ `0b85309` (run 46547618269): CodeQL 0, Dependabot 0, secret scanning 0, Scorecard 10 (3 high, 5 medium, 2 low), dependency review and SBOM success, weekly Trivy 0 critical / 53 high (none with a fix) / 228 total.
- **pip removal (#41), verified on its final head and again on `main`:** build log shows pip 26.3 installed (version assertion passed) and later uninstalled; the absence gate passed (`import pip` and `import ensurepip` fail, no pip executable, no `pip*` file or `bom.cdx.json` anywhere in the image); Trivy gate: Debian 0 findings and no Python target; the container reached Docker health `healthy` (read-only, `--cap-drop ALL`, no-new-privileges, like docker-compose) and all 6 smoke checks passed inside it (health, UI and CSP header, database, DOCX upload and parse, clean 422 on a corrupt file, fixed AI-status message, PyAV decoding a real audio file). The weekly all-severity report went from 234 to 228 findings (Python-package findings 6 to 0, MEDIUM-with-a-fix 5 to 0); HIGH/CRITICAL with a fix stays 0. No `.trivyignore` and no new ignore settings anywhere.
- **Scorecard remediation phase** (each merged with all 11 required checks passing on its final head): #52 `SECURITY.md`, #53 hash-pinned installs, #54 id-range fix, #55 Dependabot directory, #56 fuzzing. Final regression on `main` @ `02e9922`: 397 backend tests passed (2 skipped), 32 frontend tests passed, ruff and `check-sync` clean; CI, CodeQL, Security, SBOM, Scorecard, dashboard all succeeded. Scorecard re-analysis: 10 findings to 5; the 5 closed alerts are `fixed`, none dismissed.
- **Fuzzing evidence** (CI, 60 s per target): api 6,866 executions (coverage 2,999 to 6,428 edges), parsers 18,737 (1,495 to 1,988, corpus 8 to 542), upload 3,320; no crashes, hangs or violations. Locally before the first CI run: 25,000 mutated documents, 750 uploads and 4,200 API requests, which is how the id bug was found.
- **Fuzzing, second finding and the loop that closed it:** a 180 s run on `main` (manual dispatch) crashed the parser target after 1,831 executions with `NotImplementedError: zip file version 14.8`; the artifact was downloaded, replayed through the real endpoint (HTTP 500), fixed (#58, HTTP 422), and the full scheduled budget (300 s per target) was then run again on `main`. The input-validation of the manual run was also tested: `seconds_per_target=9999` is rejected before the container starts. Result after the fix, full scheduled budget on `main` (run 46563709541): parsers 59,609 executions, upload 11,103, API 5,039; no crashes, hangs or violations; the job took 18 min 7 s, inside the 25-minute timeout.
- Not verified: the container on a real Windows/Docker Desktop host (CI runs it on Linux); Dependabot's handling of `ignore` for `av` against a future *security* advisory (GitHub's documentation could not be confirmed from the primary page); AES-encrypted PDFs (no `cryptography` package in the environment); a human click-through in a desktop browser (the smoke test is automated).

## 6. Trivy `ignore-unfixed`

**Merge gate (unchanged):** `image-scan` in `security.yml` uses `HIGH,CRITICAL`, `exit-code: 1`, `ignore-unfixed: true`.
Trivy then skips any vulnerability for which the vendor has not published a fix:
- An unfixed HIGH/CRITICAL in the base image or its packages is **not** reported by the gate and does **not** fail the job.
- Such issues become visible only after a fix is released, i.e. exposure can exist while the gate stays green.
- Severity is limited to `HIGH,CRITICAL`; MEDIUM and below are not gated.
- It is a point-in-time check of the image built in CI, against the database available at run time.

**Impact of disabling it (measured):** 0 findings today versus **53 HIGH, 0 CRITICAL**, all in Debian OS packages (util-linux family, ncurses, openssl, perl-base, sqlite, systemd), none with a fix (45 `affected`, 7 `fix_deferred`). The job would fail on every run until Debian ships fixes, and the repository cannot fix them, so the setting stays on.

**Visibility (implemented):** `trivy-weekly.yml` runs every Tuesday, on manual dispatch and on PRs that touch it. It scans the same image with `ignore-unfixed: false` and all severities, never fails and never blocks, uploads `trivy-weekly.json` (90 days) and writes a counts-only summary. The security dashboard reads the artifact. First measured run on `main`: 0 critical, 53 high (all with no fix), 84 medium, 82 low, 15 unknown, 234 in total (228 in OS packages, 6 in Python packages); 0 HIGH/CRITICAL findings have a fix, i.e. what the gate fails on. The dashboard shows UNAVAILABLE, never zero, if the scan has not run or its artifact is unreadable, and STALE if it is older than 10 days. The weekly job has `contents: read` only.

## 7. Remaining limitations

Manual GitHub settings, the recommended required status checks, Scorecard details, the Trivy `ignore-unfixed` measurement and the action SHA verification are in [`SECURITY_SETTINGS.md`](SECURITY_SETTINGS.md).

1. **CodeQL:** no open alerts. The one earlier alert is fixed (section 4). CodeQL finding nothing is not proof that no vulnerabilities exist.
2. **Scorecard: 5 open findings** (3 high, 2 low), down from 26. None can be fixed by code or configuration without a decision the owner has ruled out or has not made: **Maintained** (repository created 2026-11-30; Scorecard cannot score under 90 days, earliest 2027-02-28; commits are already weekly), **Code-Review** (needs an approver other than the author), **Branch-Protection** (score 4: tiered scoring needs 1 approving reviewer in Tier 2 before the 11 required status checks in Tier 3 earn anything), **CII-Best-Practices** (the owner's badge application) and **License** (the owner's choice of licence). Details in section 9.
3. **Approvals are not required** (0), and code-owner review is not required: a one-person repository cannot approve its own PRs. The 11 required status checks and the CodeQL rule do block merges (verified, section 8). Because "branch must be up to date" is on, every PR, including Dependabot's, must be rebased onto the latest `main` and re-run its checks before it can merge.
4. **Dependency review is a required check** and fails a PR that introduces a known-vulnerable dependency (the action's default `fail-on-severity` is `low`). It only evaluates the dependencies a PR adds or changes, so it does not re-scan what is already on `main`.
5. **Actions allowlist (verified):** "selected actions": GitHub-owned actions, `aquasecurity/trivy-action` and `aquasecurity/setup-trivy` by exact commit SHA, and the wildcards `github/codeql-action@*`, `prefix-dev/setup-pixi@*` and `ossf/scorecard-action@*`. The Trivy wildcard and the unused dependency-review entry were removed. GitHub's separate "require actions to be pinned to a full-length commit SHA" option is currently **off**; every workflow already pins by SHA, so it could be enabled at no cost (optional hardening).
6. **SBOM scope:** includes dev dependencies; excludes conda-level packages (Python/Node themselves) and the container image's OS packages; not signed, attested or attached to releases.
7. **Dashboard:** weekly/manual only; PR runs mark Dependabot and secret scanning UNAVAILABLE by design; Dependency review shows "no runs on main" in the workflow table because it only runs on PRs. `SECURITY_ALERTS_TOKEN` is a PAT that expires and must be renewed (rows revert to UNAVAILABLE, not zero).
8. Secret scanning: non-provider patterns and validity checks are disabled.
9. Open PRs: **#4** (Docker Node 26), **#9** (PyAV 19) and **#14** (Tailwind CSS 4) are deliberately on hold (see `docs/DEPENDENCY_UPDATES.md`); #9 predates the `av` ignore rule and stays open until the owner closes it. #41 (pip removal), #28, #31, #32 and #34 are merged.
10. Node 20-based actions: all actions are now on versions that run on Node 24 (`setup-node` / `setup-python` 7.1.0, `upload-artifact` 7.0.2, `dependency-review-action` 5.0.1, `scorecard-action` 2.6.0). Re-check the run annotations if GitHub warns again.
11. Pixi: `pixi.lock` is refreshed by hand for Python PRs, followed by `pixi run export-requirements` (documented; `check-sync` fails until both are done); on Windows `pixi install` can fail on read-only `licenses` folders when switching package versions.
12. `SECURITY.md` was rewritten and its factual claims checked against the code; the content of `docs/INCIDENT_RESPONSE.md` was not reviewed. Having the files is not the same as the process working: the response targets are one person's best effort.
13. **Fuzzing limits:** the `Fuzz` workflow is time-boxed (60 s per target on PRs, 300 s weekly) and is not a required check, so a finding does not block a merge. It runs only on Linux (Atheris has no Windows wheel); the regular test suite replays seeds and a deterministic batch of mutations on both OSes. It runs against fakes: the real Ollama client, Whisper model and video decoding are not fuzzed. A clean run shows no violation of the stated invariants in the time spent, not the absence of bugs. Evidence of the limit: the zip bug above was missed by 60 s runs and by 25,000 local mutations and found in a 180 s run, so the weekly 300 s run is the one that matters. The API target slows over a long run (about 112 executions/s in the first minute, 16/s averaged over 300 s) because in-memory state accumulates, which limits its depth.

## 8. Final security configuration verification

Run on `main` @ `04aadee` (2026-11-30, dashboard 2026-12-01 01:10 UTC). Read-only API checks plus one temporary PR (#50, a single harmless docs file, closed unmerged, branch deleted,
file never on `main`). No bypass flag, dependency upgrade or Dependabot merge was used.

| # | Control | Result | Evidence |
|---|---|---|---|
| 1 | Main branch ruleset active, applies to the default branch, no bypass actors | PASS | "Main Branch Ruleset", enforcement `active`, `~DEFAULT_BRANCH`, bypass list empty |
| 2 | Base rules | PASS | deletion blocked, non-fast-forward (force push) blocked, pull request required (0 approvals by design, thread resolution required) |
| 3 | 11 required status checks configured | PASS | exactly: `backend (ubuntu-latest)`, `backend (windows-latest)`, `frontend`, `dependency-sync`, `docker`, `audit`, `image-scan`, `dependency-review`, `Analyze (actions)`, `Analyze (javascript-typescript)`, `Analyze (python)`; source = GitHub Actions; strict "up to date" policy on |
| 4 | All 11 checks execute and pass on a PR | PASS | on PR #50 all 11 ran and passed (plus `CodeQL` and `sbom`) |
| 5 | Ruleset blocks a merge before checks pass | PASS | `gh pr merge` (no bypass) was refused: "Repository rule violations found: 11 of 11 required status checks are expected. Code scanning is waiting for results from CodeQL"; state `BLOCKED`, then `CLEAN` only after all checks passed |
| 6 | CodeQL merge protection | PASS (configuration) | `code_scanning` rule: tool CodeQL, security alerts threshold High or higher, alerts threshold Errors; the merge was held until CodeQL results arrived; the three `Analyze` jobs are required. Not exercised: blocking on a newly introduced alert (it needs deliberately vulnerable code, which was not added) |
| 7 | Private vulnerability reporting | PASS | API: `{"enabled": true}` |
| 8 | Restricted Actions allowlist | PASS | policy `selected`; GitHub-owned allowed; 3 wildcards plus 2 exact SHAs (section 7, item 5); all 9 distinct actions used by the workflows are allowed and SHA-pinned; 0 `startup_failure` runs in the last 40 |
| 9 | Default workflow permissions | PASS | `default_workflow_permissions: read`; Actions cannot approve PRs |
| 10 | Trivy merge gate under the SHA-only allowlist | PASS | `image-scan` on PR #50: `trivy-action` and nested `setup-trivy` downloaded by their pinned SHAs and ran; Debian 0 findings; libzstd1 and pip-absence gates passed |
| 11 | Weekly Trivy report under the allowlist | PASS | manual run 46550547740 on `main`: success, artifact uploaded, counts summarised (228 total, 53 HIGH with no fix, 0 with a fix) |
| 12 | Temporary PR cleanup | PASS | #50 closed, `mergedAt` null, remote and local branch deleted, test file absent from `main` |
| 13 | Security dashboard | PASS | run 46551233443: CodeQL 0, Dependabot 0, secret scanning 0, dependency review and SBOM success, weekly Trivy row populated, all workflows on `main` succeeded |
| 14 | OpenSSF Scorecard | INFO | 10 open findings at that time (superseded: 5 after the remediation phase, section 9), unchanged until Scorecard next ran (weekly, on push to `main`, and on branch-protection-rule events); Branch-Protection is expected to improve |

Open items: none of the controls above failed. Advisory: enable GitHub's "require actions to be pinned to a full-length commit SHA" setting (all workflows already comply); approvals and code-owner review need a second maintainer.

## 9. Scorecard remediation (10 findings reviewed)

| Alert | Check | Before | Now | Resolution or reason it remains |
|---|---|---|---|---|
| #29 | Security-Policy | 4 | **fixed** | `SECURITY.md` rewritten (#52): reporting link, timelines, scope |
| #24, #25, #54 | Pinned-Dependencies (3 unhashed pip installs) | 8 | **fixed** | Hash-pinning generated from `pixi.lock` (#53); `check-sync` guards drift; no second source of truth |
| #31 | Fuzzing | 0 | **fixed** | Atheris targets and isolated CI fuzzing (#56) |
| #2 | Branch-Protection | 4 | 4 | Tiered scoring: Tier 2 needs 1 approving reviewer, so the 11 required checks (Tier 3) earn nothing yet. Needs an approval requirement, which was ruled out. |
| #27 | Code-Review | 0 | 0 | Needs a reviewer other than the author. Ruled out. |
| #26 | Maintained | 0 | 0 | Repository created 2026-11-30; the check cannot score under 90 days. Earliest: 2027-02-28. No fabricated commits. |
| #28 | CII-Best-Practices | 0 | 0 | Badge application is the owner's to make. Not done. |
| #4 | License | 0 | 0 | Choosing a licence is the owner's decision. Not done. |
