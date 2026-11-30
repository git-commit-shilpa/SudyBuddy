# StudyBuddy security implementation report

Date: 2026-11-30 · Repository: `git-commit-shilpa/SudyBuddy` · Assessed branch: `main` @ `7a84717`

Reference: [Security should not wait for scale](https://datajourneyhq.com/blog/security-should-not-wait-for-scale/).
The list of practices the blog covers was verified by the repository owner and is used as given here; this report does
not restate the blog's text.

> **Scope of claims.** Every configured scan passes on `main`, but that does **not** mean the repository is free of
> vulnerabilities. See *Remaining limitations*; one CodeQL alert and 26 Scorecard findings are still open.

## 1. Mapping to the blog's practices

| # | Practice (blog) | Implementation | Status |
|---|---|---|---|
| 1 | CodeQL | GitHub **default setup** (python, javascript-typescript, actions). The duplicate advanced `codeql` job in `security.yml` was removed (GitHub rejects its uploads while default setup is on). | ✅ running; **1 open medium alert** (see limitations) |
| 2 | Dependabot alerts | Alerts + security updates enabled; `.github/dependabot.yml` covers pip, npm, github-actions, docker. Dashboard reads the open count. | ✅ **0 open** |
| 3 | Secret scanning | Secret scanning and push protection enabled. Dashboard reports the count only; the script never reads the secret value. | ✅ **0 open** |
| 4 | GitHub Actions | Workflows: CI, Security, SBOM, Security dashboard, Scorecard, Dependency review. Repository allowlist is "selected actions". | ✅ all green on `main` |
| 5 | Public security policy / vulnerability reporting | `SECURITY.md` (added by the owner, not modified here). | ✅ present; Scorecard rates it 4/10 and its content was not reviewed here |
| 6 | CODEOWNERS | `.github/CODEOWNERS` (added by the owner). | ✅ present; code-owner review is **not** enforced by the ruleset, so it is advisory |
| 7 | CycloneDX SBOM | `sbom.yml` + `scripts/sbom.py` (`pixi run sbom`): CycloneDX 1.6 JSON for the Pixi-managed Python env (85 components) and the npm lockfile (390, as of `main` @ `7a84717`), schema-validated, uploaded as artifact `sbom-cyclonedx`. | ✅ |
| 8 | OpenSSF Scorecard | `scorecard.yml` (weekly + on push), results go to code scanning. | ✅ running; **26 open findings** |
| 9 | Least-privilege `GITHUB_TOKEN` at workflow and job level | See section 3. Repository default is read-only. | ✅ with one justified write scope |
| 10 | Dependency review | `dependency-review.yml` on PRs to `main`. | ✅ runs; fails a PR that adds a known-vulnerable dependency (action default `fail-on-severity: low`), but the ruleset does not require the check, so it does not block a merge |
| 11 | Incident response planning | `docs/INCIDENT_RESPONSE.md` (added by the owner). | ✅ present; content not reviewed here |
| 12 | Shared security dashboards | `security-dashboard.yml` + `scripts/security_dashboard.py`: job summary + `security-dashboard` artifact; counts only; unavailable metrics marked, never zero. Docs: `docs/SECURITY_DASHBOARD.md`. | ✅ verified from `main` |

## 2. Additional practices (NOT stated as blog requirements)

| Practice | Detail |
|---|---|
| Trivy container image scan | `aquasecurity/trivy-action` v0.36.0 pinned to full SHA `ed142fd0…`, `HIGH,CRITICAL`, `exit-code: 1`. |
| Action SHA pinning | Done in `sbom.yml`, `security-dashboard.yml`, `security.yml` (Trivy), `scorecard.yml`. Other workflows still use tags (see limitations). |
| Branch protection (ruleset "Main Branch Ruleset") | Pull request required, no deletion, no force-push, 0 required approvals, **no required status checks**. Added by the owner, not by this work. |
| Dependency audits | pip-audit, `npm audit --audit-level=high`, Bandit in the `Security` workflow (unchanged). |
| Image patch + CI guard | `libzstd1` upgraded in the Dockerfile; CI builds with `--pull --no-cache` and fails if the installed version is older than the fix. |
| Secret exposure control | `SECURITY_ALERTS_TOKEN` is passed only to scheduled/manual runs on the default branch (PR runs execute their own copy of the code and never receive it). |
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
| Dependabot PR for PyAV 19 (`av` upper bound `<20`) | – (compatibility, not a CVE) | **Held, not merged.** `faster-whisper` 1.2.1 calls an API PyAV 19 removed, so real transcription would break while the old fake-transcriber tests stayed green. Guarded by the audio decode tests, the `av<18` cap and a Dependabot ignore for major versions. |
| `FlashcardStudy.tsx` reset state inside an effect and silenced a dependency warning with `eslint-disable` | – (code quality) | Refactored while moving to ESLint 10 (`react-hooks/set-state-in-effect`): no effect and no suppression remains; 7 behaviour tests added. |

## 5. Verification results

- Local regression tests on `main` @ `7a84717`: **80 backend (pytest) passed, 2 skipped** (the opt-in live Whisper tests), **27 frontend (vitest) passed**, ruff, ESLint and `tsc` clean, `pixi run check-sync` in sync, `npm audit --audit-level=high` 0 vulnerabilities.
- Every merged PR had a fresh green run of the full check set on its final head (CI on Ubuntu + Windows, CodeQL, audit, image-scan, SBOM, dependency review, dependency-sync, docker) before merge. Security scanning thresholds and workflows were not changed by the dependency work.
- Security PRs: #20 (SBOM), #21 (dashboard), #22 (Security workflow fix, Trivy pin, libzstd1 patch).
- Dependabot PRs merged individually after rebase and fresh CI: #2, #6, #5, #1, #3, #8. Scorecard succeeded after #5 (codeql-action v4 upload).
- Replacement PRs merged in this order: #26 (audio tests), #27 (Dependabot config), #23 (pypdf 7 + pytest-cov 7 with refreshed `pixi.lock`), #24 (React 19), #25 (ESLint 10 + `FlashcardStudy` refactor). #25 kept `main`'s lockfile and resolved only the ESLint changes (a full regeneration would have bumped three unrelated transitive packages, so it was not used).
- Superseded Dependabot PRs #7, #11 (→ #23), #12, #13 (→ #24), #10 (→ #25) were closed automatically by Dependabot after the merges; a comment linking the replacement was added to each.
- **Live transcription:** with the real `faster-whisper` `tiny` model (PyAV 17.1.0), both synthetic fixtures (WAV and MP4) transcribe as "ATP is made in the Thylacoid membrane." A PPTX with the same clip embedded also produced `[00:00] ATP is made in the thylacoid membrane.` through the app's upload path.
- **Browser smoke test** (headless Microsoft Edge driven by Playwright, real backend and `qwen2.5:3b`, throw-away data directory), run on the React 19 build and again on the ESLint 10 build: 24 steps passed on each, with no console errors or warnings. It covered navigation, 404 page, course create/exam date/delete, PDF + DOCX + PPTX upload, viewing extracted text, notes generation and viewer, quiz (6 of 10 questions were kept as grounded, and the UI said so), flashcards (flip, rate, re-queue, mode switch, shuffle, completion), revision plan (create, tick a session, persisted) and a phone-width layout.
- Manual dashboard run from `main` @ `7a84717` (run 46516613099): CodeQL 1 open (medium), Dependabot 0 open, secret scanning 0 open, Scorecard 26 open (3 high, 21 medium, 2 low), dependency review ✅, SBOM ✅. No token-format strings in the report or log (token printed as `***`).
- Not verified: Dependabot's handling of `ignore` for `av` against a future *security* advisory (GitHub's documentation could not be confirmed from the primary page); AES-encrypted PDFs (no `cryptography` package in the environment); a human click-through in a desktop browser (the smoke test is automated).

## 6. Trivy `ignore-unfixed: true` (currently enabled)

Trivy then skips any vulnerability for which the vendor has not published a fix. Consequences:
- An unfixed HIGH/CRITICAL in the base image or its packages will **not** be reported and will **not** fail the job.
- Such issues become visible only after a fix is released, i.e. exposure can exist while the scan stays green.
- Severity is limited to `HIGH,CRITICAL`; MEDIUM and below are never reported.
- The scan is a point-in-time check of the image built in CI, against the vulnerability database available at run time.

It was left on deliberately: turning it off would fail builds on issues the team cannot yet fix. Mitigation options: a periodic
report-only run with `ignore-unfixed: false` and no failure exit code, and reviewing it manually.

## 7. Remaining limitations

Manual GitHub settings, the recommended required status checks, Scorecard details, the Trivy `ignore-unfixed` measurement and the action SHA verification are in [`SECURITY_SETTINGS.md`](SECURITY_SETTINGS.md).

1. **CodeQL: 1 open medium alert** (`py/stack-trace-exposure`, `backend/app/routers/core.py`). Not changed here; needs a code fix and review.
2. **Scorecard: 26 open findings** (3 high, 21 medium, 2 low): Pinned-Dependencies ×19 (workflow tags in `ci.yml`/`security.yml`/`dependency-review.yml`, Docker base images by tag, pip installs without hashes), Code-Review (0 approvals required, 0/9 reviewed), Branch-Protection (Scorecard cannot fully see rulesets without an elevated token), Maintained (repo is new), CII-Best-Practices, Fuzzing, License, Security-Policy (4/10).
3. **No required status checks** in the ruleset, and 0 required approvals: the green checks are advisory and do not block merges. Code-owner review is not required.
4. **Dependency review is not a required check**, so its failure does not block a merge. (An earlier version of this report said the action never fails; that was wrong: its default `fail-on-severity` is `low`.)
5. Allowlist entry `aquasecurity/trivy-action@*` is broader than needed; the pinned SHA is also listed, so the wildcard could be removed.
6. **SBOM scope:** includes dev dependencies; excludes conda-level packages (Python/Node themselves) and the container image's OS packages; not signed, attested or attached to releases.
7. **Dashboard:** weekly/manual only; PR runs mark Dependabot and secret scanning UNAVAILABLE by design; Dependency review shows "no runs on main" in the workflow table because it only runs on PRs. `SECURITY_ALERTS_TOKEN` is a PAT that expires and must be renewed (rows revert to UNAVAILABLE, not zero).
8. Secret scanning: non-provider patterns and validity checks are disabled.
9. Open Dependabot PRs: **#4** (Docker Node 26), **#9** (PyAV 19) and **#14** (Tailwind CSS 4) are deliberately on hold (see `docs/DEPENDENCY_UPDATES.md`); #28 (GitHub Actions group), #30, #31 and #32 (npm) were opened by the new configuration after the merges and have not been reviewed. #9 predates the `av` ignore rule, so it stays open until closed by the owner.
10. GitHub warned that Node 20-based actions are being forced to Node 24; several were bumped (`setup-node`, `setup-python`, others), and #28 covers more. Re-check the warnings after #28.
11. Pixi: `pixi.lock` is refreshed by hand for Python PRs (documented); on Windows `pixi install` can fail on read-only `licenses` folders when switching package versions.
12. Contents of `SECURITY.md` and `INCIDENT_RESPONSE.md` were not reviewed; having the files is not the same as the process working.
