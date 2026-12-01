# Changelog

All notable changes to StudyBuddy are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) (see [Releases and versioning](README.md#releases-and-versioning)).
Human-written release notes for each release are in [docs/release-notes](docs/release-notes/).

## [Unreleased]

## [0.1.0] - 2026-12-01

First tagged release. Full notes: [docs/release-notes/v0.1.0.md](docs/release-notes/v0.1.0.md).

### Added
- Courses with PDF, PowerPoint and Word uploads; text, speaker notes, tables, images (local vision model) and embedded audio/video (local Whisper) are read per page, slide or section.
- Grounded generation with a local Ollama model: complete notes, quizzes (single-select, multiple-select, true/false), flashcards with Leitner spaced repetition, and a deterministic day-by-day revision plan.
- Settings page for choosing a local model; everything is stored in SQLite with Alembic migrations and a backup before upgrades.
- Windows-first setup (`setup.ps1`, `run.ps1`), Pixi environment, and a hardened Docker image.
- Security tooling: CodeQL, Bandit, Ruff, ESLint, `pip-audit`, `npm audit`, Trivy, dependency review, CycloneDX SBOM, Dependabot, OpenSSF Scorecard, and Atheris fuzzing of the parsers, the upload endpoint and the JSON API.
- `SECURITY.md` (private vulnerability reporting), `CONTRIBUTING.md`, incident-response and security-settings documentation, MIT license.
- Branch protection with 11 required status checks and a CodeQL merge rule.

### Changed
- Python dependencies are installed in Docker with `--require-hashes` from requirements generated from `pixi.lock`; Actions are pinned by commit SHA and base images by digest.
- `pip` is removed from the final Docker image.
- Dependency updates before the release: React 19, ESLint 10, jsdom 31, `react-markdown` 10, `lucide-react` 1.x, `pypdf` 7, `pytest-cov` 7.

### Fixed
- Flashcard "due today" / "mastered" counts were stale after a study session.
- A crafted zip-based upload with an unsupported extract version returned HTTP 500; it is now rejected with 422.
- Out-of-range ids in API requests returned HTTP 500; they are now rejected with 422.
- AI-status and model-setting endpoints no longer return exception text.
- Node >=22.22.2 is required, matching the frontend tooling.

### Security
- Updated `aquasecurity/trivy-action` to a SHA-pinned v0.36.0 (GHSA-69fq-xp46-6x23 / CVE-2026-33634, CI tooling).
- Upgraded `libzstd1` in the image (CVE-2026-124851) and removed `pip` from it.
- Fixed CodeQL `py/stack-trace-exposure` in the AI-status endpoints.
- Updated the dev-only `cross-spawn` to 7.1.2 (GHSA-ghv9-86vm-4v8m, GHSA-w3gc-668g-rf8f).
- No CVE or advisory has been assigned to StudyBuddy's own code. This is not a statement that the software has no vulnerabilities.

[Unreleased]: https://github.com/git-commit-shilpa/SudyBuddy/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/git-commit-shilpa/SudyBuddy/releases/tag/v0.1.0
