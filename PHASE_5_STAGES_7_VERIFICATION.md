# Phase 5 Stage 7 — Verification record and checklist

## Checks performed while preparing this package

- Inspected the supplied Stage 1–6 source ZIP and confirmed it contained the four Compose services and the two existing named volumes.
- Updated Compose so the API health check probes `/health` and the dashboard waits for API health.
- Updated API image content to include Alembic config and migration files.
- Switched dashboard image to Node.js 26 LTS, lockfile-required `npm ci`, and an unprivileged Nginx runtime listening on 8080.
- Added a PowerShell lockfile/bootstrap script, clean package builder, ZIP scanner and deployment/final verification documentation.
- Node.js 26 was verified as Active LTS for the December 2026 release window. The selected official Node image tag and unprivileged Nginx image/tag were checked against their publishers' current listings.
- Python syntax checks and release-scanner tests must be re-run from the final package after download.

## Not executed in this preparation environment

- `npm install --package-lock-only`: npm registry lookup failed with `EAI_AGAIN registry.npmjs.org`.
- `npm ci`, `npm run test`, `npm run build`: could not run because the lockfile was absent and npm registry/dependencies were unavailable.
- `docker compose config`, `docker compose build`, container health checks and non-root runtime check: Docker CLI is unavailable here.
- Live GitHub OAuth, GitHub App webhook and real GitHub Actions PR flow: require the user's GitHub credentials and an accessible test repository.

No package-lock file was fabricated. The Dockerfile intentionally fails until a real `apps/dashboard/package-lock.json` is generated and committed using `scripts/prepare_dashboard_lock.ps1`.

## Required target-machine checks

Follow `documentation/PHASE_5_VERIFICATION.md` for the full acceptance procedure. Minimum Stage 7 checks:

```powershell
.\scripts\prepare_dashboard_lock.ps1
docker compose config
docker compose build api dashboard
docker compose up -d api dashboard
docker compose ps
Invoke-RestMethod http://localhost:8000/health
Invoke-WebRequest http://localhost:3000 -UseBasicParsing
docker compose exec dashboard id
docker compose exec api python -m alembic -c alembic.ini upgrade head
python scripts/package_release.py --source . --output "$env:TEMP\ai-code-review-assistant-phase5-release.zip"
python scripts/scan_release.py "$env:TEMP\ai-code-review-assistant-phase5-release.zip"
```

Then run the complete backend/frontend suites and the real same-repository PR end-to-end scenario. A check not run is **not verified**, not passed.

## Stage 7 changed files

See `PHASE_5_STAGES_7_MANIFEST.txt` and the Stage 7 overlay archive for the exact file list.
