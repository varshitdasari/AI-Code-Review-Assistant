# Phase 5 — Stage 7: Docker, deployment, documentation and release packaging

## What this stage completes

Stage 7 hardens the existing Phase 5 Compose layout without replacing services or database volumes. It adds an API health check, makes the dashboard wait for a healthy API, includes Alembic files in the API image, uses `npm ci` in the dashboard build, serves the dashboard from a non-root Nginx container, documents deployment, and adds a clean ZIP packager plus a fail-closed release scanner.

## Files changed

- `docker-compose.yml` — API HTTP health check; dashboard depends on API `service_healthy`; dashboard host/container mapping is `3000:8080`. Existing services and named volumes remain.
- `apps/api/Dockerfile` — copies the Alembic migration folder and root Alembic configuration into the API image.
- `apps/dashboard/Dockerfile` — Node.js 26 LTS builder, lockfile-required `npm ci`, and non-root Nginx runtime on port 8080.
- `apps/dashboard/nginx.conf` — listens on 8080 for the unprivileged image and disables the Nginx version banner; existing CSP/security headers and API reverse proxy are retained.
- `scripts/prepare_dashboard_lock.ps1` — creates the lockfile on a machine with npm registry access when missing, then runs `npm ci`, frontend tests and build.
- `scripts/package_release.py` — packages a clean source ZIP while excluding local secrets, private keys, dependencies, caches, generated reports and build output.
- `scripts/scan_release.py` — fails on prohibited archive paths and likely credential strings. It permits `.env.example` placeholders and two exact synthetic API-key strings used by Phase 4 test data.
- `README.md`, `README_DEPLOYMENT.md`, `documentation/PHASE_5_GUIDE.md`, `documentation/PHASE_5_ARCHITECTURE.md`, `documentation/PHASE_5_STRUCTURE.md`, `documentation/PHASE_5_VERIFICATION.md` — consolidated project/deployment documentation and final acceptance steps.
- `PHASE_5_STAGES_1_2_GUIDE.md`, `PHASE_5_STAGES_3_4_GUIDE.md`, `PHASE_5_STAGES_5_6_GUIDE.md`, `README_PHASE_5_FILES.txt`, and historical manifest headers — marked/updated so early-stage instructions do not conflict with the final Stage 5–7 setup.

## Important lockfile note

The Stage 1–6 source archive used to build this stage did not contain `apps/dashboard/package-lock.json`. The npm registry was unreachable from the preparation environment (`EAI_AGAIN`), so a real lockfile and its transitive integrity metadata could not be generated here. I have not fabricated one.

The dashboard Dockerfile deliberately requires `package-lock.json` and runs `npm ci`. Before the first Docker build, generate the lockfile on your Windows machine with npm registry access:

```powershell
Set-Location C:\Projects\ai-code-review-assistant
.\scripts\prepare_dashboard_lock.ps1
```

Review and commit `apps/dashboard/package-lock.json`. If your current working project already has the lockfile from your previous `npm install`, preserve it and run `npm ci` to confirm it matches `package.json`.

The Node base image is `node:26-alpine`; Node 26 is in Active LTS in the December 2026 release schedule. The runtime image is the verified publisher's `nginx/nginx-unprivileged:1.31-alpine`, which listens on 8080 and runs without root. See the [Node.js release schedule](https://github.com/nodejs/Release), [official Node image tags](https://hub.docker.com/_/node), and [unprivileged Nginx image documentation](https://hub.docker.com/r/nginx/nginx-unprivileged).

## 1. Back up the project

Run in PowerShell. The backup must be outside the project folder:

```powershell
$Project = "C:\Projects\ai-code-review-assistant"
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Backup = "C:\Projects\ai-code-review-assistant-backup-stage7-$Stamp"
if (!(Test-Path $Project)) { throw "Project folder not found: $Project" }
if (Test-Path $Backup) { throw "Backup already exists: $Backup" }
Copy-Item -LiteralPath $Project -Destination $Backup -Recurse
Write-Host "Backup created: $Backup"
```

Do not replace `.env`, `secrets/github-app-private-key.pem`, or `benchmarks/configs/models.json` with sample files from an archive. Do not run `docker compose down -v`.

## 2. Apply the Stage 7 overlay

Download `PHASE_5_STAGES_7_OVERLAY.zip` and extract it into the existing repository root. Example:

```powershell
$Project = "C:\Projects\ai-code-review-assistant"
$Zip = Join-Path $HOME "Downloads\PHASE_5_STAGES_7_OVERLAY.zip"
$Temp = Join-Path $env:TEMP "phase5-stage7-overlay"
if (!(Test-Path $Zip)) { throw "Overlay ZIP not found: $Zip" }
if (Test-Path $Temp) { Remove-Item $Temp -Recurse -Force }
New-Item -ItemType Directory -Path $Temp | Out-Null
Expand-Archive -LiteralPath $Zip -DestinationPath $Temp -Force
Copy-Item -Path (Join-Path $Temp "*") -Destination $Project -Recurse -Force
```

Inspect `git status` / `git diff` after extraction. The overlay only contains Stage 7 files listed above and this guide/manifest.

## 3. Generate and verify the dashboard lockfile

```powershell
Set-Location $Project
.\scripts\prepare_dashboard_lock.ps1
```

The script checks Node/npm, generates the lockfile only if missing, performs `npm ci`, runs `npm run test`, and runs `npm run build`. If npm cannot reach `https://registry.npmjs.org`, fix local network/proxy access and retry. Do not switch the Dockerfile back to `npm install` or hand-edit lockfile metadata.

Commit `apps/dashboard/package-lock.json` alongside `package.json`.

## 4. Validate Compose before changing running services

```powershell
Set-Location $Project
docker compose config
```

Check that services remain `api`, `dashboard`, `postgres`, `redis` and volumes remain `postgres_data` and `tree_sitter_cache`. Confirm:

- API health check calls `http://127.0.0.1:8000/health` using Python's standard library.
- Dashboard waits for API `service_healthy`.
- Dashboard maps host port 3000 to container port 8080.
- PostgreSQL and Redis health checks and dependencies remain.

## 5. Build and start

```powershell
docker compose build api dashboard
docker compose up -d api dashboard
docker compose ps
```

Expected status is `healthy` for the API and dashboard after their health checks complete. Confirm locally:

```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-WebRequest http://localhost:3000 -UseBasicParsing
docker compose exec dashboard id
docker compose logs --tail 100 api
docker compose logs --tail 100 dashboard
```

`docker compose exec dashboard id` should show a non-zero UID. The browser URL remains `http://localhost:3000`; only the container-side Nginx port changed to 8080.

## 6. Apply Alembic migration

The API Dockerfile now copies `apps/api/alembic` and `alembic.ini`. From the project root, run:

```powershell
docker compose exec api python -m alembic -c alembic.ini upgrade head
docker compose exec api python -m alembic -c alembic.ini current
```

The Stage 3 migration creates only `pr_reviews`, `review_findings` and their indexes when they do not exist, and records the Alembic revision. The API's existing startup `create_all()` remains; the migration uses `IF NOT EXISTS` so it can run after that bootstrap path. Inspect the database and confirm Phase 1/2 tables and data are still present.

Do not run `docker compose down -v`.

## 7. Generate and scan a clean release ZIP

Use an output path outside the repository so a previous archive cannot be included in the next archive:

```powershell
python scripts/package_release.py --source . --output "$env:TEMP\ai-code-review-assistant-phase5-release.zip"
python scripts/scan_release.py "$env:TEMP\ai-code-review-assistant-phase5-release.zip"
```

The packager excludes `.env`, other private `.env.*` files, `.git`, `secrets/`, `*.pem`, `models.json`, `node_modules`, `dist`, Python bytecode/caches, `.venv`, coverage output, generated benchmark reports and log files. `.env.example` is permitted and must contain placeholders only.

The scanner checks ZIP CRCs and fails if a forbidden path or likely credential string is present. It never prints the detected credential value; it reports only the archive path and line number. The scanner permits two exact fake keys retained in the benchmark/test fixtures so that those synthetic test cases are not misidentified as real credentials.

## 8. Final tests

Run all commands in `documentation/PHASE_5_VERIFICATION.md`. In particular:

```powershell
$env:PYTHONPATH = "apps/api;packages"
python -m pytest -q
Set-Location apps\dashboard
npm ci
npm run test
npm run build
Set-Location ..\..
docker compose config
docker compose build api dashboard
```

Then complete the live checks in the verification guide: authenticated dashboard, production cookie settings in production configuration, one same-repository test PR through the GitHub Action, idempotent repeated trigger, persisted findings/hotspot updates, and a Phase 4 evaluation report visible in the dashboard.

## 9. What this stage does not claim

The preparation environment has no Docker CLI and could not reach the npm registry. Therefore the Docker image builds, Compose runtime health, Windows lockfile generation, `npm ci`, frontend tests/build and real GitHub PR end-to-end flow have not been executed here. Stage 7 code and docs are packaged, but Phase 5 is not accepted as complete until those checks pass on the target machine. Production security and operations review is also separate from this local Compose hardening.
