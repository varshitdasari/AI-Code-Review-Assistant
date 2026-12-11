# Phase 5 — Stages 3 + 4 Implementation Guide

> **Historical stage guide:** this document describes the Stage 3–4 checkpoint. Stages 5–7 subsequently added GitHub OAuth/session authentication, CI integration and deployment hardening. Follow `documentation/PHASE_5_GUIDE.md` and `README_DEPLOYMENT.md` for the final combined Phase 5 configuration.

## What this delivery adds

This package continues from the Stage 1 + 2 source snapshot you supplied. It adds real pull-request review persistence and connects the existing ReviewOps dashboard pages to those records.

### Stage 3 — Real review history and finding persistence

- Adds two additive SQLAlchemy tables: `pr_reviews` and `review_findings`.
- Adds a first Alembic migration that creates only those two tables and their indexes. It does not alter or drop Phase 1/2 tables.
- Persists the review metadata and accepted findings after GitHub inline comments and the PR walkthrough have been attempted.
- Persistence is best-effort. A database write failure is logged and does not change the findings, prevent GitHub comments, or fail the webhook review.
- Persists review metadata even when a PR contains no reviewable text diff; that review has zero findings and zero files reviewed.
- Redacts private-key blocks, credential assignments, bearer credentials, GitHub-style tokens and long token-like strings before storing summary/evidence/description text. It does not store entire source files.
- Uses the idempotency identity `(repository, pull_number, head_sha, delivery_id)` when a delivery ID is supplied. The existing webhook controller does not currently pass the header value into `review_pull_request`, so the webhook persistence fallback is `(repository, pull_number, head_sha)`. The existing `AuditEvent` delivery de-duplication in `main.py` remains unchanged.
- Replaces the dashboard's AuditEvent-based review list with typed PR review list/detail endpoints.
- Adds server-side overview aggregates, weighted file hotspots, and repository indexing counts.

### Stage 4 — Dashboard pages on real data

- Overview: total reviews, processed/failed review totals, accepted findings, critical/high counts, severity/category charts, 14-day review activity and recent PR activity.
- Pull request reviews: search, repository, status, severity and date filters; bounded pagination; links to review details.
- Review detail: accepted findings, severity/category/rule, file and line, confidence, redacted evidence, publication state and GitHub comment URL.
- File hotspots: repository/date filters, severity/category totals, and weighted ranking (`critical=5`, `high=3`, `medium=2`, `low=1`), with latest-finding timestamp as the tie-breaker.
- Repositories: indexed file, AST chunk, symbol, import and reference counts.
- Empty/loading/error states and mocked frontend tests are included.

The page styling continues the dark ReviewOps layout shown in the supplied dashboard screenshot.

## Important compatibility notes

1. **Do not replace your whole project with the overlay.** Extract the overlay into the existing repository root and allow it to overwrite only the paths it contains.
2. **Do not run `docker compose down -v`.** It would remove the existing PostgreSQL volume.
3. Your API startup currently calls `Base.metadata.create_all()`. On API restart it will create the two new tables if missing. This is the existing local setup path and does not reset existing data. The Alembic migration is included for explicit/versioned schema management. Stage 7 updates the API Dockerfile to copy the migration folder and `alembic.ini` into the image; see `PHASE_5_STAGES_7_GUIDE.md` for the container command.
4. Existing `AuditEvent` rows are not backfilled into `pr_reviews`. This is deliberate: an audit record is not proof that accepted findings were persisted. The dashboard will show PR reviews recorded after this feature is installed. Historical audit totals remain in the existing audit table and are not deleted.
5. At this Stage 3–4 checkpoint, dashboard access still used the temporary Stage 1/2 API-key connection. Stage 5 replaced it with GitHub OAuth and signed session cookies; the final application must use OAuth.
6. No live LLM calls are made by the added tests. The review hook test mocks GitHub and database services.
7. The current webhook duplicate-delivery protection and signature verification are unchanged. No files in `packages/`, `benchmarks/`, or `datasets/` were intentionally modified.

## Install the overlay on Windows

Open PowerShell and set your project path:

```powershell
$Project = "C:\Projects\ai-code-review-assistant"
$Zip = "$HOME\Downloads\PHASE_5_STAGES_3_4_OVERLAY.zip"
```

Make a backup outside the project folder:

```powershell
$Backup = "C:\Projects\ai-code-review-assistant-backup-stage3-4-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
Copy-Item -LiteralPath $Project -Destination $Backup -Recurse
```

Extract the overlay into the existing project root:

```powershell
Expand-Archive -LiteralPath $Zip -DestinationPath $Project -Force
```

The overlay preserves repository-relative paths such as `apps\api\app\...`. It also places the two Stage 3/4 guide files in the project root.

## Install and run with Docker Compose

From the project root:

```powershell
Set-Location $Project
docker compose config
docker compose up -d --build api dashboard
docker compose ps
docker compose logs --tail 150 api
docker compose logs --tail 100 dashboard
```

The API startup schema initialization adds `pr_reviews` and `review_findings` if they do not exist. Keep your existing `.env` and the PostgreSQL volume. Do not remove or recreate volumes.

Open the dashboard:

```text
http://localhost:3000
```

Connect using the same local API access token configured in `.env`. If an old session is open, choose Disconnect and reconnect so the browser makes fresh requests against the new API responses.

## Optional: apply the Alembic migration from the host

The migration is a PostgreSQL migration. Use this only when you have the API Python dependencies installed on the host and PostgreSQL is reachable on `localhost:5432` (the compose file publishes that port).

```powershell
Set-Location $Project
python -m pip install -r apps/api/requirements.txt
$env:PYTHONPATH = "apps/api;packages"
$env:DATABASE_URL = "postgresql+psycopg://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>"
python -m alembic -c alembic.ini upgrade head
```

Replace the three placeholders with the values already configured in your local `.env`; do not paste credentials into chat or commit them. If you rely on the current `Base.metadata.create_all()` startup path, this explicit Alembic command is not required for your local development environment. Do not run both approaches against a different database by mistake.

## Run backend tests

Activate the Python environment you already use for the project, then run from the root:

```powershell
Set-Location $Project
$env:PYTHONPATH = "apps/api;packages"
python -m pytest apps/api/tests/test_review_persistence.py apps/api/tests/test_review_persistence_hook.py apps/api/tests/test_dashboard_persistence_api.py apps/api/tests/test_dashboard_api.py -q
python -m pytest -q
```

The first command isolates Stage 3/4 persistence and dashboard behavior. The second runs the complete project test suite; it requires all project dependencies, including `tree-sitter-language-pack` and `pgvector`, to be installed.

## Run frontend tests and production build

```powershell
Set-Location $Project
.\scripts\prepare_dashboard_lock.ps1
```

The original Stage 1/2 source had no `package-lock.json`. Stage 7 introduces a lockfile-generation script and updates the dashboard Dockerfile to use `npm ci`. Generate and commit `apps/dashboard/package-lock.json` before building the final Docker image.

## Verify the real dashboard flow

1. Confirm the API and dashboard containers are healthy/running.
2. Confirm the database contains `pr_reviews` and `review_findings` (for example, inspect the tables in pgAdmin).
3. Generate a new pull request review through the existing GitHub App webhook. Existing audit events are not backfilled.
4. Open **Pull request reviews**. Confirm the new PR appears, and try search/status/severity/date filters.
5. Open the review detail. Confirm accepted findings appear with file/line, confidence, redacted evidence, publication state and GitHub comment URL.
6. Open **File hotspots**. Confirm files group by repository/path and sort by weighted severity, then newest finding.
7. Open **Repositories**. Confirm files/chunks/symbols/imports/references align with the indexed repository tables.
8. Open **Overview**. Confirm KPIs, charts and the activity line use persisted review/finding records rather than webhook audit totals.

## Stage 3/4 changed files

### Backend

- `apps/api/app/database/models.py` — additive `PRReview` and `ReviewFinding` models and indexes.
- `apps/api/app/services/review_persistence.py` — new redaction, idempotent persistence helpers.
- `apps/api/app/services/review_service.py` — one guarded persistence helper called after publication, including no-reviewable-diff runs; publication logic is unchanged.
- `apps/api/app/api/v1/dashboard.py` — typed review, detail, overview, hotspot and repository endpoints; Stage 2 evaluation routes retained.
- `apps/api/app/schemas/dashboard.py` — new typed dashboard response schemas.
- `apps/api/alembic/env.py`, `apps/api/alembic/versions/20261207_01_pr_review_persistence.py`, `alembic.ini` — new migration configuration and additive migration.
- `apps/api/requirements.txt` — adds Alembic dependency.
- `apps/api/tests/test_review_persistence.py`, `test_review_persistence_hook.py`, `test_dashboard_persistence_api.py` — new Stage 3/4 tests.
- `apps/api/tests/test_dashboard_api.py` — adapts Stage 2 evaluation assertions to typed responses.

### Frontend

- `apps/dashboard/src/types.ts`, `lib/api.ts` — persisted review and dashboard response types/API calls.
- `apps/dashboard/src/pages/Overview.tsx`, `Reviews.tsx`, `ReviewDetail.tsx`, `Hotspots.tsx`, `Repositories.tsx` — real data pages.
- `apps/dashboard/src/pages/pages.test.tsx` — mocked page state/data tests.
- `apps/dashboard/src/styles.css` — Stage 3/4 layout styles consistent with the current ReviewOps theme.

## Known boundary before Stage 5

At this Stage 3–4 checkpoint, the API-key/sessionStorage connection was temporary. Stage 5 adds OAuth/session authentication, Stage 6 adds the CI endpoint and reusable Action, and Stage 7 adds deployment and packaging hardening. Those later stage implementations are part of the final combined source package.
