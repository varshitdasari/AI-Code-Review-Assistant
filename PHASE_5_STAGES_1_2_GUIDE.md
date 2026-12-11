# Phase 5 — Combined Stage 1 + Stage 2 Delivery

> **Historical stage guide:** this document describes the Stage 1–2 checkpoint only. It predates persistence, GitHub OAuth, CI and Stage 7 deployment hardening. For the current combined Phase 5 setup, use `documentation/PHASE_5_GUIDE.md`, `README_DEPLOYMENT.md` and `PHASE_5_STAGES_7_GUIDE.md`. In the final Stages 1–7 application, authenticate with GitHub OAuth; do not use the temporary API-key/sessionStorage instructions below.

## Scope

This delivery combines the Stage 1 dashboard foundation and Stage 2 trustworthy evaluation reporting. It is based on the Phase 5 Stage 1 source snapshot supplied for this task.

**Included:**

- Stage 1: React dashboard routing, page-level lazy loading, TanStack Query, reusable loading/error/empty states, frontend tests, and the CSS/Vite type declaration.
- Stage 2: model-level benchmark quality metrics, invalid-run detection, separate development and holdout trends, invalid-run filtering, evaluation filters and pagination, a dedicated evaluation detail API, and path traversal/symlink protection.

**Not included:** Stages 3–7. Review/finding persistence, real hotspot analytics, OAuth/session authentication, the CI endpoint and reusable GitHub Action, and final deployment hardening remain future work. Do not treat this package as the entire Phase 5 implementation.

Phase 1–4 application behavior, benchmark scoring, prompts, review rules, webhook processing, and duplicate-delivery handling were not intentionally changed. The implementation is limited to Phase 5 dashboard/API files and their tests/docs.

## Important validity rule

Phase 4 writes `case_failure_rate`, `failed_or_partial_cases`, `expected_findings`, `predicted_findings`, and `clean_case_accuracy` on each `model_comparison` row in `summary.json` (not at the summary root). The dashboard now preserves those values per model.

A model result is marked valid only when its `case_failure_rate` is present and is **10% or less**. A rate above 10%, or a missing rate, marks that model invalid. A run is valid only when it contains model rows and every included model row is valid. This is a dashboard quality gate; it does not alter Phase 4 metric calculations or rewrite report files.

The sample benchmark reports in the supplied project currently have case failure rates above 10%, so they will be shown as **Invalid** and excluded from trend charts by default. Enable **Include invalid runs in trends** to inspect those historical scores. This is expected behavior, not a failed dashboard load.

## 1. Back up the project

Run in PowerShell:

```powershell
$Project = "C:\Projects\ai-code-review-assistant"
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Backup = "C:\Projects\ai-code-review-assistant-backup-phase5-$Stamp"
if (!(Test-Path $Project)) { throw "Project folder not found: $Project" }
if (Test-Path $Backup) { throw "Backup path already exists: $Backup" }
Copy-Item -LiteralPath $Project -Destination $Backup -Recurse
Write-Host "Backup created: $Backup"
```

Keep your local `.env`, private key, webhook secret, and model credentials out of downloaded ZIPs and source control. The delivery packages omit local environment files, private keys, `.git`, model secrets, caches, dependencies, and build output. Preserve your existing `.env` and `secrets/` locally; do not replace them with sample values.

**Do not run `docker compose down -v`.** It can delete the PostgreSQL data volume.

## 2. Apply the combined Stage 1 + 2 overlay

Download `PHASE_5_STAGES_1_2_OVERLAY.zip`, then run:

```powershell
$Project = "C:\Projects\ai-code-review-assistant"
$Zip = Join-Path $env:USERPROFILE "Downloads\PHASE_5_STAGES_1_2_OVERLAY.zip"
$Temp = Join-Path $env:TEMP "phase5-stages-1-2-overlay"
if (!(Test-Path $Zip)) { throw "ZIP not found: $Zip" }
if (Test-Path $Temp) { Remove-Item -LiteralPath $Temp -Recurse -Force }
New-Item -ItemType Directory -Path $Temp | Out-Null
Expand-Archive -LiteralPath $Zip -DestinationPath $Temp -Force
Copy-Item -Path (Join-Path $Temp "*") -Destination $Project -Recurse -Force
```

The overlay includes the Stage 1 dashboard files and the Stage 2 evaluation API/UI updates. It also includes the Phase 5 router registration and dashboard Compose service from the supplied Stage 1 baseline. Review your Git diff after copying. Do not replace unrelated custom edits.

The separate `ai-code-review-assistant-phase5-stages-1-2-full-source.zip` is a clean project snapshot for reference or a fresh checkout. Do **not** blindly extract the full-source archive over your active project; use the overlay for merging.

## 3. Install and verify the frontend

For the historical Stage 1–2 checkpoint, Node.js 22.12 or newer was supported. In the final Stage 1–7 project, generate/verify the committed lockfile and use the Node 26 LTS container build as described in `PHASE_5_STAGES_7_GUIDE.md`.

```powershell
Set-Location C:\Projects\ai-code-review-assistant
.\scripts\prepare_dashboard_lock.ps1
```

The frontend suite currently contains **24 tests**. `npm run build` runs the strict TypeScript check and then Vite's production build. Do not remove strict TypeScript settings or suppress errors to force a green build.

For local frontend development, start the API separately and run:

```powershell
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` calls to `http://localhost:8000`.

## 4. Verify the backend

From the project root in PowerShell:

```powershell
Set-Location C:\Projects\ai-code-review-assistant
$env:PYTHONPATH = "apps/api;packages"
python -m pytest apps/api/tests/test_dashboard_api.py -q
```

The Stage 2 backend test file currently contains **14 tests** covering:

- Summary metric mapping and the 10% validity threshold.
- Missing failure-rate handling.
- Corrupt JSON report skipping.
- Split and model ID filters.
- Limit/offset pagination.
- Evaluation detail model and ablation results.
- Invalid run IDs and path traversal rejection.
- Unknown report IDs returning 404.
- Escaping symlink rejection (the symlink-specific test skips if Windows permissions do not allow creating a symlink).

After that, run the existing project tests without editing Phase 1–4 logic:

```powershell
python -m pytest -q
```

## 5. Build and start with Docker

From the project root:

```powershell
docker compose config
docker compose build api dashboard
docker compose up -d api dashboard
docker compose ps
```

At the historical Stage 1–2 checkpoint, the UI used a development API-key connection. That temporary behavior was replaced in Stage 5. In the final Phase 5 application, open `http://localhost:3000` and sign in with an allowlisted GitHub OAuth account; do not use the Stage 1–2 API-key/sessionStorage connection.

Inspect service logs if necessary:

```powershell
docker compose logs --tail=100 api
docker compose logs --tail=100 dashboard
Invoke-RestMethod http://localhost:8000/health
```

## 6. What changed

### Stage 1 — frontend foundation

- `apps/dashboard/src/vite-env.d.ts`: Vite client type declaration for CSS imports.
- `apps/dashboard/src/App.tsx`: route table for `/`, `/reviews`, `/reviews/:id`, `/hotspots`, `/evaluations`, `/evaluations/:runId`, and `/repositories`; page-level lazy loading; removed the fake static user identity chip.
- `apps/dashboard/src/main.tsx`, `src/lib/queryClient.ts`: React Router and shared TanStack Query setup.
- `apps/dashboard/src/components/QueryStates.tsx`: common loading, error and empty states.
- `apps/dashboard/src/pages/*`: query-backed dashboard pages and detail routes.
- `apps/dashboard/src/pages/pages.test.tsx` and `src/test/*`: frontend test suite and test setup.
- `apps/dashboard/package.json`, `vite.config.ts`, `.dockerignore`, and supporting dashboard config: frontend test/build setup.

### Stage 2 — reliable evaluation reporting

- `apps/api/app/api/v1/dashboard_utils.py`: passes model-level failure and quality fields through from Phase 4 report rows and calculates `is_valid`.
- `apps/api/app/api/v1/dashboard.py`: adds split/model filters, bounded pagination, safe summary-path resolution, and `GET /api/v1/dashboard/evaluations/{run_id}`.
- `apps/api/tests/test_dashboard_api.py`: Stage 2 backend regression tests.
- `apps/dashboard/src/types.ts`, `src/lib/api.ts`: updated evaluation types, filter query construction and run-detail request.
- `apps/dashboard/src/pages/Evaluations.tsx`: separate dev/holdout trends, invalid badge/toggle, filters, pagination, TP/FP/FN, F1 confidence interval, line localization and judge metrics.
- `apps/dashboard/src/pages/EvaluationDetail.tsx`: dedicated detail API, run quality metrics, model comparison and available critic/RAG ablations.
- `apps/dashboard/src/styles.css`: Stage 2 filter, status, summary and pagination styles.

## 7. New evaluation API contract

List and filter saved reports:

```text
GET /api/v1/dashboard/evaluations?split=dev&model_id=gemini-candidate&limit=10&offset=0
```

- `split`: optional `dev` or `holdout`.
- `model_id`: optional exact model identifier.
- `limit`: 1–50 (default 12).
- `offset`: 0–10000 (default 0).
- `count` is the total number of filtered runs before pagination.

Get one run:

```text
GET /api/v1/dashboard/evaluations/20261207T094245Z_7f60614c
```

The run ID must match the safe alphanumeric/underscore/hyphen format. The API resolves the summary path and verifies it remains inside the configured reports directory. Invalid path-like IDs return HTTP 400; unknown, corrupt, mismatched, or escaping-symlink reports return HTTP 404. Existing dashboard API-key protection applies to both endpoints.

## 8. Known limitations and acceptance status

- Stage 1 and Stage 2 source code is included.
- Backend Stage 2 tests were run during preparation: **14 passed**. In this build environment, PostgreSQL/pgvector driver packages were unavailable, so the unit tests were executed with a temporary local import shim for the database session/pgvector module; that shim is **not** part of the delivery. Re-run using the project's normal requirements or Docker environment on Windows.
- Python syntax compilation passed for the changed backend files.
- TypeScript/TSX syntax transpilation passed for 20 source files. At this historical checkpoint, full frontend install/test/build were not run because the npm registry was unreachable. Stage 7 adds `scripts/prepare_dashboard_lock.ps1` to generate the lockfile, run `npm ci`, tests and the production build on the target machine.
- Docker CLI was unavailable in the preparation environment; Docker build and Compose startup remain to be verified locally.
- The complete Phase 1–4 test suite was not rerun as part of this package preparation. Run `python -m pytest -q` locally after the dashboard tests pass.

Do not proceed to Stage 3 until the frontend tests/build, backend test file, existing Phase 1–4 tests, and Docker dashboard build are green on your project.

## 9. Rollback

Stop only the dashboard service if you need to return to the previous UI:

```powershell
docker compose stop dashboard
```

For code rollback, restore the changed Phase 5 files from your pre-change backup or use your Git revert. Do not delete database volumes.
