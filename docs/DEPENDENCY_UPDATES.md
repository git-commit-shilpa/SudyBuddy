# Dependency updates

How Dependabot PRs are handled in StudyBuddy and why. Related: `.github/dependabot.yml`, `docs/SECURITY_DASHBOARD.md`.

## Handling a Dependabot PR

| Ecosystem | What to do |
|---|---|
| github-actions | One grouped PR per week. Check the workflows still pass, merge. Actions must be GitHub-owned or on the repository allowlist (Settings, Actions, General). |
| npm (`/frontend`) | Grouped: `react*`, ESLint tooling, and minor/patch. Run lint, typecheck, test, build with Node 22 (as CI does). Majors (react, vite, vitest, react-router, tailwind) need a full run. |
| pip (`/backend`) | Dependabot edits `pyproject.toml` only. **Run `pixi lock` and then `pixi run export-requirements` on the PR branch and commit `pixi.lock` and `docker/runtime-requirements.txt`**; until then `dependency-sync` (`pixi install --locked`, `pixi run check-sync`) fails. Then run the backend tests. |
| docker | Check the web build stage and that the Node version matches CI/Pixi (see Holds). |

### Hash-pinned Docker runtime dependencies (no second lockfile)

`pixi.lock` is the only source of truth for Python dependency versions and hashes. The Docker image installs its runtime
dependencies with `pip install --require-hashes -r docker/runtime-requirements.txt`, and that file is **generated** from
`pixi.lock` (`pixi run export-requirements`, `scripts/export_requirements.py`): the runtime dependency closure of
`backend/pyproject.toml` (no extras, so no dev tools) for linux-64 and Python 3.12, with the wheel hashes the lock records. It is
never edited by hand, and `pixi run check-sync` (CI: `dependency-sync`) fails if it differs from what the lock produces, so the two
cannot drift. The CI `backend` and `audit` jobs run in the same locked Pixi environment instead of a fresh `pip install` resolve.

Consequence: the image contains exactly the versions in `pixi.lock` (before, it resolved the newest versions allowed by the bounds at
build time), and a dependency bump reaches the image only through a reviewed PR that refreshes the lock. The trade-off is that CI no longer
notices on its own that a brand-new upstream release breaks the app: that is now caught on the Dependabot PR that proposes it.

### Refreshing `pixi.lock` for a Dependabot pip PR

```
git fetch origin && git checkout dependabot/pip/backend/<branch>
pixi lock                       # re-resolves; for a pure bound change this keeps installed versions (1-line diff)
pixi update --no-install <pkg>  # only if you also want the package to move to the newest allowed version
pixi install --locked && pixi run test-backend && pixi run lint-backend
pixi run export-requirements    # regenerate docker/runtime-requirements.txt from the refreshed lock
git add pixi.lock docker/runtime-requirements.txt && git commit && git push
```

Verified on this repository: widening `pypdf<7` to `<8` and running `pixi lock` changed one line of `pixi.lock` and left
pypdf at 6.21.4. Upgrading is a separate, deliberate `pixi update pypdf` (6.21.4 to 7.2.0).

On Windows `pixi` can fail to switch an environment between two lock states ("Access is denied" while removing a
package's `licenses` folder). Delete the stale package folders under `.pixi/envs/default/Lib/site-packages` and run
`pixi install` again.

## Automating `pixi.lock`: investigation and decision

Goal: refresh the lock for Dependabot pip PRs without granting workflows broad write permission.

| Option | Needs | Problem |
|---|---|---|
| Workflow on the Dependabot PR runs `pixi lock` and pushes a commit | `contents: write` | Workflows started by Dependabot get a read-only token. A commit pushed with `GITHUB_TOKEN` does not trigger other workflows, so the new commit would have no CI. |
| Same, via `pull_request_target` | write token | Runs with base-repo privileges next to PR-controlled files; the classic "pwn request" shape. `actions/checkout@v7` also blocks fork checkouts there. |
| Scheduled/dispatch workflow that runs `pixi lock` and opens a PR | `contents: write`, `pull-requests: write` | This repository has "Allow GitHub Actions to create and approve pull requests" **disabled**, and PRs opened with `GITHUB_TOKEN` do not start CI either. Would need a PAT or GitHub App. |
| Weaken CI (drop `locked: true`) | none | Removes the guarantee that `pixi.lock` matches `pyproject.toml`. **Rejected.** |
| Human/agent runs `pixi lock` on the PR branch (above) | none | One extra commit per Python PR. |

**Decision: keep CI read-only and do the lock refresh by hand** (a one-line change for bound-only PRs). The failing
`dependency-sync` check is the safety net: an unrefreshed lock cannot be merged unnoticed. If the volume of Python PRs
grows, the next step would be a dedicated GitHub App or fine-grained token limited to `contents: write` on `dependabot/*`
branches, stored as an Actions secret; that is a conscious permission grant and was not made here.

The python group in `dependabot.yml` already batches minor/patch bumps into one PR, so there is usually one lock refresh
per week.

## Dependabot configuration review

| Setting | Choice | Reason |
|---|---|---|
| Frequency | weekly (Monday) for all ecosystems, unchanged | Enough for a small project; security updates are not tied to the schedule. |
| `cooldown` (pip, npm) | 3 days default, 14 days for majors | Newly published releases (including compromised ones) get a few days to be noticed. Applies to version updates only, never to security updates (per GitHub's options reference). |
| github-actions group `actions` | all actions in one PR | Separate PRs edit adjacent lines in the same workflows and conflict after every merge. |
| npm groups `react`, `eslint-tooling`, `npm-minor-patch` | related packages together | A lone `react` or `@types/react` bump fails npm peer checks; ESLint 10 needs `@eslint/js` and `eslint-plugin-react-hooks` 7. A package joins the first matching group. |
| pip group `python-minor-patch` | unchanged | |
| `ignore` for `av` majors | `update-types: [version-update:semver-major]` | See below. |

### PyAV guard (and what it does not touch)

`av` is declared `>=13,<18` and Dependabot is told not to propose major bumps: faster-whisper 1.2.1 (latest) passes
`metadata_errors=` to `av.open`, which PyAV 19 removed, so transcription breaks at run time. Three independent layers:

1. `pyproject.toml` cap `av<18`.
2. `ignore` rule in `dependabot.yml` for **major version updates only**.
3. `tests/test_audio_pipeline.py` runs the real decoder, so any attempt to raise the cap fails CI (verified: 5 of 6 tests fail with PyAV 19.0.2).

Security monitoring: Dependabot **alerts** come from the advisory database and do not depend on `dependabot.yml`;
the security dashboard keeps counting them. The `ignore` rule uses `update-types` (not `versions`) because GitHub
documents `update-types` as affecting version updates. GitHub's documentation was only partly verifiable here (the
`ignore` section could not be read verbatim), so if an advisory ever lands for `av`, confirm a security-update PR is
opened or that the dashboard shows the alert, and lift the rule if needed.

Remove the rule when faster-whisper releases support for the newer PyAV and the live transcription test
(`STUDYBUDDY_LIVE_WHISPER=1`) passes.

## Holds

| PR | Why held | Exit criterion |
|---|---|---|
| Docker `node:22-alpine` to `26-alpine` | CI and Pixi test on Node 22 while the image would build on Node 26 | Decide the Node version once (Pixi `nodejs`, CI `node-version`, Dockerfile) and move them together. |
| `av` 19 | faster-whisper incompatibility (above) | faster-whisper supports PyAV 19. |
| `tailwindcss` 4 | Needs the `@tailwindcss/postcss` plugin, CSS entry and config migration; there are no visual regression tests | A dedicated migration PR with a manual UI review. |

## Repository hygiene note

`frontend/tsconfig.tsbuildinfo` is a TypeScript build cache. It used to be tracked, so every `tsc -b` run modified it;
it is now untracked and ignored (`*.tsbuildinfo` in `.gitignore`).

## Node.js version

`pixi.toml` requires `nodejs >=22.22.2,<23`. `jsdom` 31 declares `node ^22.22.2 || ^24.15.0 || >=26` and
`@testing-library/jest-dom` 7 declares `node >=22`, so Node 20 and older 22.x patch releases are no longer supported for the
frontend tests. CI uses `node-version: 22` (latest 22.x); the Docker build stage uses `node:22-alpine`.

## pip in the Docker image

The `python:3.12-slim` base image ships pip 25.0.1 (12 known advisories). The Dockerfile installs a patched pip from
`docker/pip-bootstrap/requirements.txt` with `--require-hashes` **for the build only**: it fails the build unless the installed version
equals the one pinned there, uses it to install the app, then removes pip (and the stdlib `ensurepip`, whose bundled wheel
is the vulnerable 25.0.1) so the final image has no pip. Nothing at run time needs it (the app code and all 52 runtime
distributions were checked for imports and calls of pip). Why remove it instead of just upgrading: pip 26.x ships an SBOM
(`pip/_vendor/bom.cdx.json`) listing its vendored `setuptools 70.3.0`, which Trivy reports as CVE-2025-47273 even though
the vulnerable module is not in pip's vendored copy; removing pip avoids both that and the 12 advisories without a suppression.

CI checks the result: the `image-scan` job fails if `pip`/`ensurepip` can be imported, a pip executable is on `PATH`, or any
`pip*` file or `bom.cdx.json` is left in the image; the `docker` job starts the container (read-only, no capabilities, like
docker-compose), waits for the Docker health status and runs `scripts/docker_smoke.py` inside it.

Dependabot watches `/docker/pip-bootstrap` (the build-stage pip); it is in its own directory so that Dependabot never sees the generated `docker/runtime-requirements.txt`. If a Dependabot PR bumps the version without refreshing the hashes, the
`docker` job fails on the hash mismatch; fix it by copying the new wheel and sdist SHA-256 values from the file list on
pypi.org/project/pip.

## Python base image: runtime and fuzz images move together

`Dockerfile` (runtime) and `fuzz/Dockerfile` (fuzzing) must use the identical `python:<minor>-slim@sha256:...` base, and it must match the Python in
`pixi.toml`. `docker/runtime-requirements.txt` is generated from `pixi.lock` with hash-pinned wheels for that one Python, so `pip install --require-hashes`
fails on any other interpreter (this is why Dependabot's `python:3.15-slim` PRs fail: the build refuses wheels it has no hash for). Moving to a new Python
minor is therefore a migration, not a base-image bump: change the Python in `pixi.toml`, refresh `pixi.lock`, run `pixi run export-requirements`, and update both
Dockerfiles in one change. `backend/tests/test_python_version_lockstep.py` fails if the two images differ, if either is not digest-pinned, or if they do not match
Pixi and the generated requirements. Dependabot's docker entry covers both directories and groups the python image so one PR updates both.
