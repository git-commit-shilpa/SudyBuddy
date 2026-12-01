# Security Policy

StudyBuddy is a local-first study app (React front end, FastAPI + SQLite back end, a local Ollama model). It is maintained by one person,
on a best-effort basis. This policy says how to report a security vulnerability, what you can expect, and what is in scope.

## Supported versions

StudyBuddy releases follow [Semantic Versioning](https://semver.org/) (see the [README](README.md#releases-and-versioning)). The project is at 0.x,
so only the latest release and the `main` branch receive security fixes; fixes are released as PATCH versions and listed in [CHANGELOG.md](CHANGELOG.md).

| Version | Supported |
|---|---|
| `main` (latest commit) | Yes |
| Latest release (currently `v0.1.0`) | Yes |
| Anything else (older commits, forks, local modifications) | No |

## Reporting a vulnerability

**Please report vulnerabilities privately. Do not open a public issue, pull request or discussion for a security problem.**

Use GitHub private vulnerability reporting:

**<https://github.com/git-commit-shilpa/SudyBuddy/security/advisories/new>**

(Repository page > **Security** tab > **Report a vulnerability**.) Only you and the maintainer can see the report, and GitHub keeps the conversation,
any fix and the later advisory together.

A useful report contains:

- what the vulnerability is and which component it is in (for example file parsing, the upload endpoint, an API route, the Docker image, a GitHub Actions workflow);
- the commit you tested, and the steps or a small proof of concept that reproduce it;
- the impact you expect (for example reading files outside the data directory, running code, exposing data, bypassing a security check).

Please do not include real personal data or other people's documents in a report. A synthetic file that triggers the problem is ideal.

## What to expect

This is a one-person project, so the timelines below are targets, not guarantees. If one is going to slip, you will be told in the report thread.

| Step | Target |
|---|---|
| Acknowledgement that the report was received | within 7 days |
| Initial assessment: accepted, declined (with the reason), or more information needed | within 14 days |
| Fix or mitigation for an accepted **critical** or **high** severity vulnerability | within 30 days |
| Fix or mitigation for an accepted **medium** severity vulnerability | within 60 days |
| Fix or mitigation for an accepted **low** severity vulnerability | within 90 days |
| Status updates while a report is open | at least every 14 days |

If a report is declined, for example because it is out of scope or is not reproducible, the reason is given in the thread and you are welcome to reply with more detail.

## Coordinated disclosure

- Please keep the details private until a fix is available, or until 90 days after you reported it, whichever comes first. Longer or shorter periods can be agreed in the report thread when there is a good reason.
- Once a fix is merged, the vulnerability is disclosed through a GitHub Security Advisory (with a CVE where one applies), crediting you if you want to be credited.
- If the vulnerability is being actively exploited, say so in the report; it will be handled first.

## Scope

In scope (examples):

- parsing of uploaded PDF, PowerPoint and Word files and of audio or video embedded in them (memory safety of dependencies aside, for example crashes, hangs, path handling, resource abuse that bypasses the documented limits);
- the HTTP API and the upload validation (injection, path traversal, authorization or validation bypass, information disclosure such as stack traces or internal paths in responses);
- the web front end (cross-site scripting, unsafe rendering of generated or uploaded content, content-security-policy bypass);
- the Docker image and `docker-compose.yml` hardening;
- the repository's supply chain: GitHub Actions workflows, token permissions, dependency and image pinning.

Out of scope:

- vulnerabilities in third-party software that StudyBuddy only uses (Ollama, the language models, Python, Node.js, GitHub itself): please report those upstream; do tell us if StudyBuddy uses them in an unsafe way;
- findings that need an attacker to already control the computer or the account running StudyBuddy;
- the default setup binds to `127.0.0.1` and has no user accounts by design; reports that only apply after the owner deliberately exposes it to a network are low priority unless the documented configuration invites it;
- denial of service by sending files or requests that are far larger than the documented limits;
- missing hardening headers or best-practice suggestions without a demonstrated impact (these are welcome as normal issues).

## Good-faith research

Testing against your own local instance of StudyBuddy is welcome and will not be treated as an attack. Please do not test against anyone else's
installation, and do not access, modify or keep data that is not yours.

## How vulnerabilities are handled internally

See [docs/INCIDENT_RESPONSE.md](docs/INCIDENT_RESPONSE.md). Automated checks that run on every pull request (CodeQL, Dependabot alerts, secret
scanning, dependency review, OpenSSF Scorecard, a container image scan) are described in [docs/SECURITY_IMPLEMENTATION_REPORT.md](docs/SECURITY_IMPLEMENTATION_REPORT.md).
