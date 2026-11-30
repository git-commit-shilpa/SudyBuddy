---
name: dependabot
description: Audit StudyBuddy's dependencies without changing anything — detect vulnerable Python/npm packages, compare declared vs locked vs installed versions, recommend exact fixes, and verify remediation after the user applies them. Use when the user types /dependabot or asks about vulnerable, outdated or out-of-sync dependencies, Dependabot alerts, pip-audit or npm audit results.
disable-model-invocation: false
allowed-tools: Bash(pixi run python scripts/dependency_report.py*), Bash(pixi run python scripts/check_deps_sync.py*), Bash(pixi run check-sync*), Bash(python scripts/dependency_report.py*), Bash(python scripts/check_deps_sync.py*), Read, Grep, Glob
---

# /dependabot — read-only dependency audit

**Hard rule: never edit, install, upgrade or lock anything while using this skill.** That means no
`pip install`, `npm install/update/audit fix`, `pixi add/update/install`, and no edits to
`pyproject.toml`, `package.json`, `package-lock.json`, `pixi.toml` or `pixi.lock`. You only *read*,
*run the report*, and *tell the user what to do*. The user applies the fix (or explicitly asks you to
in a separate, later request).

## Steps

1. **Detect** — run the report from the repo root **inside the Pixi environment** (that is the "installed" set being scanned):
   ```
   pixi run python scripts/dependency_report.py --json > "$TEMP/studybuddy-before.json"   # save a baseline
   pixi run python scripts/dependency_report.py                                           # readable version
   ```
   (Writing the baseline to a temp path is the only file this skill may create — never inside the repo's manifests.)
   Also run `pixi run check-sync` to confirm manifests and lock files agree.
2. **Compare versions** — for each package show *declared range → locked version → installed version*.
   Call out any row whose status isn't `ok` (`NOT INSTALLED`, `OUTSIDE DECLARED RANGE`,
   `INSTALLED != LOCKED`, `LOCK MISSING`). Explain the drift in plain words: e.g. "the lock says 5.0.1 but 5.0.0 is installed, so `npm ci` was not run".
3. **Triage vulnerabilities** — group by severity (critical → low), say whether each package is a
   *direct* or *transitive* dependency, and whether the fix is inside the declared range (safe, just
   refresh the lock) or needs a manifest change / is a breaking major bump. If pip-audit/npm audit
   could not run (offline), say so — do not claim the project is clean.
4. **Recommend** — give a numbered, copy-pasteable list for the user to run, in this order, each with
   the reason and risk:
   - Python: edit the bound in `backend/pyproject.toml` if needed → `pixi install` (refreshes `pixi.lock`)
     or, without Pixi, `.venv\Scripts\python.exe -m pip install -e "backend[dev]"`.
   - npm: `npm install <pkg>@<fixed>` in `frontend/` (or `npm audit fix` for non-breaking), which refreshes the lock.
   - Always finish with: `pixi run test`, `pixi run check-sync`, `pixi run audit`.
   Note that Dependabot itself (`.github/dependabot.yml`) opens PRs for pip, npm, GitHub Actions and
   Docker; mention if an open Dependabot PR likely covers the finding (`gh pr list --label dependencies` is read-only and allowed).
5. **Verify** (only after the user says they applied the fixes) — re-run and compare to the baseline:
   ```
   pixi run python scripts/dependency_report.py --compare "$TEMP/studybuddy-before.json"
   pixi run check-sync
   ```
   Report exactly what was fixed, what remains, and anything new. Only say "remediated" when the
   report ends with `VERIFIED` and both commands exit 0. Offer to run the test suites too.

## Output format

Finish with a short table (package · declared · locked · installed · issue · recommended action) and a
one-line verdict: **Clean**, **Action recommended**, or **Could not complete (offline/tool missing)**.
