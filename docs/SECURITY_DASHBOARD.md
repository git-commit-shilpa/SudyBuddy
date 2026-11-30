# Security dashboard

The `Security dashboard` workflow (`.github/workflows/security-dashboard.yml`, script `scripts/security_dashboard.py`)
publishes a Markdown summary to the job summary and as the `security-dashboard` artifact. It runs weekly (Mondays),
on manual dispatch, and on pull requests that change the dashboard itself.

**Branch assessed:** always the repository's default branch (`main`), shown at the top of the report together with its
head commit. When the run is triggered from another ref (for example a PR), the report says so; the data is still
for `main`. To inspect another branch locally: `DASHBOARD_BRANCH=<branch> python scripts/security_dashboard.py --repo owner/name`.

The report contains counts only: no alert details, package names, advisory ids or secret values. A metric that
cannot be read is shown as **UNAVAILABLE** with a reason, never as zero.

## Workflow token (`GITHUB_TOKEN`) permissions

| Permission | Why |
|---|---|
| `contents: read` | check out the script |
| `actions: read` | latest workflow runs, SBOM artifact download |
| `security-events: read` | CodeQL and Scorecard code-scanning alerts |

Everything else is `none` (`permissions: {}` at the workflow level).

## Optional: Dependabot and secret-scanning data

`GITHUB_TOKEN` cannot read Dependabot or secret-scanning alerts (GitHub does not offer those scopes to it). Without the
secret below, those two rows are marked UNAVAILABLE.

Create a **fine-grained personal access token** (Settings → Developer settings → Personal access tokens →
Fine-grained tokens) with exactly:

| Setting | Value |
|---|---|
| Resource owner | the account/organisation that owns this repository |
| Repository access | **Only select repositories** → this repository only |
| Repository permission: **Dependabot alerts** | **Read-only** |
| Repository permission: **Secret scanning alerts** | **Read-only** |
| Repository permission: Metadata | Read-only (added automatically, mandatory) |
| All other repository / account permissions | No access |
| Expiration | shortest practical (e.g. 90 days); renew before it lapses |

Then add it as a repository **Actions** secret named `SECURITY_ALERTS_TOKEN` (Settings → Secrets and variables →
Actions → New repository secret). Do not add it as a Dependabot secret and never commit it.

Notes:
- Endpoints used: `GET /repos/{owner}/{repo}/dependabot/alerts` and `GET /repos/{owner}/{repo}/secret-scanning/alerts`.
- The secret-scanning API returns the leaked secret in its `secret` field. The script only counts alerts and never reads
  that field, but the token itself can read it, so treat the token as sensitive and keep it scoped to this one repo.
- **Trusted contexts only:** the workflow passes the secret solely to `schedule` / `workflow_dispatch` runs on the default branch.
  Pull-request runs (including same-repo PRs, which execute their own copy of the workflow and script) and manual runs
  from other branches never receive it, so those runs show the two rows as UNAVAILABLE. To see the numbers, run the
  workflow manually from `main` (Actions → Security dashboard → Run workflow) or wait for the weekly run.
- GitHub masks the secret in logs (`***`); the script never prints it and reports only HTTP status codes on errors.
- If the token expires or loses access, the rows return to UNAVAILABLE (HTTP 401/403) rather than silently showing zero.

## Required GitHub Actions allowlist entries

The dashboard uses only GitHub-owned actions (`actions/checkout`, `actions/upload-artifact`), already allowed.
