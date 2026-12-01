# Repository security settings and manual changes

Companion to `SECURITY_IMPLEMENTATION_REPORT.md`. Everything here was measured on `main` on 2026-11-30. Items marked
**Manual** cannot be changed from a pull request: they are GitHub settings only the repository owner can change.

## 1. Mandatory status checks for the `main` ruleset

> **Status: configured and verified** on 2026-11-30 (see section 8 of `SECURITY_IMPLEMENTATION_REPORT.md`): the 11 checks below are required, with the
> "branch must be up to date" policy and the CodeQL code-scanning rule; private vulnerability reporting is on; the allowlist is trimmed. The text below is the original
> recommendation and rationale. Still optional: GitHub's "require actions to be pinned to a full-length commit SHA" setting (all workflows already comply), and
> required approvals / code-owner review once there is a second maintainer.

Current ruleset ("Main Branch Ruleset", applies to the default branch, no bypass actors): blocks deletion and force
pushes, requires a pull request with **0 approvals** and resolved review threads. It has **no required status checks**,
so a PR can be merged while red. This is the single most useful change (it is also what OpenSSF Scorecard's
Branch-Protection finding says: "no status checks found to merge onto branch 'main'").

### Recommended required checks (exact names as GitHub reports them)

| Check | Workflow | Why it should block a merge |
|---|---|---|
| `backend (ubuntu-latest)` | CI | Backend tests + ruff. |
| `backend (windows-latest)` | CI | Windows is a first-class target. |
| `frontend` | CI | Lint, typecheck, tests, build. |
| `dependency-sync` | CI | `pixi.lock` / `package-lock.json` consistency with the manifests. |
| `docker` | CI | The image must build. |
| `audit` | Security | pip-audit, `npm audit --audit-level=high`, Bandit. |
| `image-scan` | Security | Trivy (HIGH/CRITICAL, fixable) plus the libzstd1 version gate. |
| `dependency-review` | Dependency review | Fails a PR that introduces a known-vulnerable dependency (the action's default `fail-on-severity` is `low`, documented in its README at the pinned commit). Without the ruleset requiring it, that failure does not stop a merge. |
| `Analyze (python)`, `Analyze (javascript-typescript)`, `Analyze (actions)` | CodeQL (default setup) | The analyses must complete. |

Optional: `sbom` (informational; fails only if generation breaks). Do **not** require `CodeQL` as a status check; use the
"Require code scanning results" rule below instead, which is what gates *new alerts*.

Why these are safe to require: no workflow uses path filters, so every check above except the three `Analyze` ones runs on
every pull request. The names above are the job names; GitHub matches a required check by that name, so renaming a job
silently unprotects it.

**Known limitation: `Analyze` checks on dependency-only Dependabot PRs.** CodeQL *default setup* decides per PR whether
there is anything to analyse. For a Dependabot PR that changes only manifests/lockfiles (for example
`frontend/package.json` and `package-lock.json`) it does not create the three `Analyze` checks at all; GitHub shows a single
`CodeQL` check that is "skipped". Because the ruleset requires those three names, the PR stays `BLOCKED` ("base branch
policy prohibits the merge") even though every other check is green. This was observed on #45, #46 and #47. (An earlier
version of this document claimed the required checks always run on Dependabot PRs; that was wrong for this PR type.)
Dependabot PRs that touch a GitHub Actions workflow or other analysable files do get the checks.

**Reviewed workaround: replacement PR.** Nothing is bypassed and no rule is relaxed:

1. Review the Dependabot PR (release notes, compatibility, `npm audit`/`pip-audit`, lockfile consistency, tests).
2. Create a branch from current `main` and `git cherry-pick -x` the Dependabot commit, so the change is byte-identical and
   attributed. Do not hand-edit the lockfile.
3. Open a normal PR. CodeQL runs on it, so all 11 required checks are produced and must pass; merge it after the usual
   up-to-date sync.
4. Dependabot closes its own PR once the change is on `main` (or `@dependabot recreate`/close it).

Limitations: it is manual (one extra PR per dependency-only Dependabot PR); the replacement is authored by a person, so the
review in step 1 is what actually gates it, not Dependabot's provenance; and it only works because the diff is identical, so
never use it to sneak in additional changes.

Owner-side alternative (not applied): remove the three `Analyze` checks from the required list and rely on the
*Require code scanning results* rule. I could not verify that rule still blocks when CodeQL is skipped, so this repository
keeps the checks required and uses the workaround above.

### Manual steps (Settings > Rules > Rulesets > Main Branch Ruleset)

1. **Require status checks to pass**: add the checks in the table.
   Optional: *Require branches to be up to date before merging* (stricter, but every merge forces a re-sync and a
   fresh CI run for every other open PR; I did that by hand for each PR in the Dependabot work and it is slow).
2. **Require code scanning results**: tool `CodeQL`, security alerts threshold `High or higher`, alerts threshold
   `Errors` (blocks a PR that introduces a new serious alert).
3. Keep *Block force pushes* and *Restrict deletions* as they are.

### Decisions only the owner can make

| Setting | Effect | Trade-off for a one-person repository |
|---|---|---|
| Required approvals = 1 (Scorecard: Code-Review, Branch-Protection "does not require approvers") | Scorecard score improves | GitHub never lets an author approve their own PR, so the only maintainer could not merge anything. Needs a second reviewer or a bypass actor for the owner. Leave at 0 until there is a second maintainer. |
| Require review from Code Owners | `.github/CODEOWNERS` becomes enforceable | Same self-approval problem. |
| Dismiss stale approvals on new commits; require approval of the most recent push | Scorecard Branch-Protection items | Only meaningful once approvals are required. |
| Add the owner as a *bypass actor* (pull requests only) | Lets the owner merge in an emergency | Weakens the rule on purpose; use only with required approvals on. |
| Add a `LICENSE` file | Fixes Scorecard "License" | Choosing a licence is a legal decision, not made here. |
| Remove `github/dependency-review-action@*` from the Actions allowlist | Smaller allowlist | The workflow uses `actions/dependency-review-action`, which is GitHub-owned and already allowed, so this entry is unused. |
| Remove `aquasecurity/trivy-action@*` from the allowlist | Only the pinned SHA `ed142fd0...` can run | Future Trivy bumps then need an allowlist edit first, which is a reasonable gate for a security tool. The SHA entry (and nested `aquasecurity/setup-trivy@3fb12ec1...`) must stay. |
| Turn on *Private vulnerability reporting* (Settings > Code security) | Gives `SECURITY.md` a working reporting channel (Scorecard Security-Policy is 4/10) | None. |

## 2. OpenSSF Scorecard: the findings that remain (5 of the original 26)

Status on `main` @ `02e9922`, Scorecard analysis of 2026-12-01 02:22 UTC. Resolved findings were closed by Scorecard's own re-analysis
(alert state `fixed`), never dismissed. Criteria are from `ossf/scorecard` `docs/checks.md` and its source.

| Finding | Score | Why it remains | What would change it |
|---|---|---|---|
| **Maintained** (high) | 0 | Not about activity. The check refuses to score any repository **younger than 90 days**, and this one was created 2026-11-30. Commits are already weekly. | Time only: the earliest it can score is **2027-02-28**. Fabricating commits is the one thing that must not be done. |
| **Code-Review** (high) | 0 | It counts changesets approved by someone other than the author (0 of 10). | A second reviewer. Ruled out for now. |
| **Branch-Protection** (high) | 4 | Tiered scoring: a tier must be **fully** satisfied before the next one earns points. Tier 1 (no force push, no deletion) is met (3 points). **Tier 2 requires "at least 1 reviewer for approval"**, which is not met, so Tier 3 (required status checks, which *are* configured, 11 of them) currently earns nothing. The 4 is Tier 1 plus partial Tier 2 (pull request required, branch up to date). | Only an approval requirement lifts it. The four remaining warnings are `stale review dismissal`, `does not require approvers`, `codeowners review is not required`, `last push approval is disabled`. |
| **CII-Best-Practices** (low) | 0 | No OpenSSF Best Practices badge. | The owner applying for the badge (not done on their behalf). |
| **License** (low) | 0 | No `LICENSE` file. | The owner choosing a licence (a legal decision). |

Resolved in this phase: Security-Policy (a real `SECURITY.md`), Fuzzing (Atheris), and all three Pinned-Dependencies findings.

Optional, owner-only: enabling the ruleset option "Require approval of the most recent reviewable push" would add partial Tier 2 credit; with
**0** required approvals it should have no practical effect, but that behaviour was not verified (changing the ruleset was out of scope).

## 3. Pinned dependencies

Pinned-Dependencies had 19 findings. All 19 are resolved: 16 earlier (14 workflow action references and 2 Docker base images) and the last 3 (unhashed `pip install`s) in this phase.

* **Actions:** every `uses:` references a full 40-character commit SHA with the version in a trailing comment. Dependabot's `github-actions`
  ecosystem updates both, so pinning does not freeze them.
* **Docker base images:** `FROM ...@sha256:...` (tag kept for readability). Dependabot's `docker` ecosystem updates digests. The Dockerfile still upgrades
  `libzstd1` and CI still builds with `--pull --no-cache` and fails if it is older than the fix.
* **pip installs, without a second lockfile.** `pixi.lock` stays the only source of truth. `scripts/export_requirements.py` generates
  `docker/runtime-requirements.txt` from it (the runtime dependency closure of `backend/pyproject.toml`, no extras, linux-64, Python 3.12, with the
  wheel hashes `pixi.lock` records: 52 packages). `pixi run check-sync` (CI `dependency-sync`) fails if the file differs from what the lock produces.
  The Docker image and the fuzz image install it with `pip install --require-hashes --no-deps`; the project itself is no longer pip-installed (it already ran from
  source in the working directory). The CI `backend` (Ubuntu + Windows) and `audit` jobs run in the locked Pixi environment instead of `pip install -e backend[dev]`.
  What Scorecard accepts, from its source: `--require-hashes`, or an editable `--no-deps` install from a local path, or `.whl` files only.
  Trade-offs: the image contains exactly the versions in `pixi.lock` (before: the newest the bounds allowed at build time), and CI no longer notices on its own that a brand-new
  upstream release breaks the app (caught on the Dependabot PR that proposes it). A Python dependency PR now needs `pixi lock` **and** `pixi run export-requirements`.
* The pip bootstrap pin (`docker/pip-bootstrap/requirements.txt`) is in its own directory so Dependabot never sees the generated file.

### Action SHA verification

Each SHA below was resolved (and, for pre-existing pins, cross-checked) through the GitHub API against the official
repository; for a pre-existing pin, "verified" means the commit exists in that repository **and** the tag named in the
comment points at exactly that commit.

| Action | Pinned commit | Version | How it was checked |
|---|---|---|---|
| `actions/checkout` | `3d3c42e5aac5ba805825da76410c181273ba90b1` | v7.0.1 (= `v7`) | Tag `v7` and `v7.0.1` resolve to this commit |
| `actions/setup-python` | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` | v7.1.0 (= `v7`) | Tag resolves to this commit |
| `actions/setup-node` | `949feb2413d6458794dcd2491c4babbbce0c15c1` | v7.1.0 (= `v7`) | Tag resolves to this commit |
| `actions/dependency-review-action` | `2031cfc080254a8a887f58cffee85186f0e49e48` | v4.9.0 | `v4` is a *branch* here; its head equals tag `v4.9.0` |
| `actions/upload-artifact` | `4cec3d8aa04e39d1a68397de0c4cd6fb9dce8ec1` | v4.6.1 | Existing pin verified |
| `prefix-dev/setup-pixi` | `9936258fee697aff89b3fed6ca1f80a382ef694e` | v0.11.3 | Tag resolves to this commit; existing pin verified |
| `github/codeql-action` (`upload-sarif`) | `915412ff23e8b7659517e607487dbeae018f2934` | v4.39.5 (= `v4`) | Tag resolves to this commit |
| `ossf/scorecard-action` | `f49aabe0b5af0936a0987cfb85d86b75731b0186` | v2.4.1 | Existing pin verified |
| `aquasecurity/trivy-action` | `ed142fd0673e97e23eac54620cfb913e5ce36c25` | v0.36.0 | Existing pin verified |

Limits: this proves the commit is in the official repository and carries the stated tag. It does not prove the code at
that commit is free of defects, and a repository owner who is compromised can still publish a bad release, which is why
Dependabot version PRs for these actions still need a look before merging.

## 4. Trivy `ignore-unfixed`

Setting today: `severity: HIGH,CRITICAL`, `exit-code: 1`, `ignore-unfixed: true`. Measured by running the same image
(built from the current Dockerfile, Debian 13.8) with `ignore-unfixed: false` in report-only mode (a throw-away PR,
closed; nothing was merged or changed on `main`):

| Scan | Debian OS packages | Python packages |
|---|---:|---:|
| Current gate (HIGH,CRITICAL, unfixed ignored) | **0** | 0 |
| HIGH,CRITICAL, unfixed **included** | **53 HIGH, 0 CRITICAL** | 0 |
| All severities, unfixed included | 228 (15 unknown, 81 low, 79 medium, 53 high) | 6 (1 low, 5 medium, all in `pip` 25.0.1; **0 now that pip is removed from the image**, total 228 on `main` @ `0b85309`) |

What the 53 HIGH findings are: about 20 packages of the Debian base image (the util-linux family: `bsdutils`, `mount`,
`login`, `libmount1`, `libblkid1`, `libuuid1`, ...; plus `ncurses`, `libsqlite3-0`, `libsystemd0`, `libudev1`, `libacl1`,
`openssl`, `perl-base`). All have an empty "Fixed Version": 45 have Debian status `affected` (no fix released) and 7 are
`fix_deferred` (Debian chose to postpone the fix).

Impact of turning `ignore-unfixed` off:

* The `image-scan` job would fail on every run, on every PR, until Debian ships fixes. Nothing in this repository can fix
  them (the Dockerfile already upgrades what has a fix), so a permanently red required check would be ignored or removed.
* It would not make the image safer; it would make the gate noisy. The ignored findings are real, though: a green scan
  does not mean the image has no HIGH issues.
* Findings below HIGH (MEDIUM and LOW) are not gated either way.

Decision taken: `ignore-unfixed: true` stays for the gate, and a **report-only weekly job** (`trivy-weekly.yml`) now scans
with `ignore-unfixed: false` and all severities, uploads the JSON, and feeds counts to the security dashboard (see
`SECURITY_DASHBOARD.md`).

### Resolved: `pip` in the image (PR #41, option A chosen by the owner)

`pip` 25.0.1 in the base image had 12 advisories (Trivy: 5 MEDIUM, 1 LOW). Upgrading to pip 26.3 (hash-pinned) cleared them
(`pip-audit` and OSV: none) but made the HIGH gate fail: pip 26.3 ships `pip/_vendor/bom.cdx.json`, an SBOM that lists its
vendored `setuptools 70.3.0`, and Trivy reported **CVE-2025-47273** against it. That is very likely a false positive (the
vulnerable `setuptools.package_index` is not in pip's vendored copy, which has only `pkg_resources/__init__.py`), and it was not
suppressed. Instead, since nothing at run time needs pip, it is removed from the final image: pip 26.3 (hash-pinned, version
asserted) is used for the build only, then pip and the stdlib `ensurepip` are deleted. CI fails if either is importable, a pip
executable is on `PATH`, or any `pip*` file or `bom.cdx.json` remains, and the `docker` job runs the real container with a
smoke test. Result: no pip findings and no vendored-setuptools finding; no ignore rule exists anywhere.
