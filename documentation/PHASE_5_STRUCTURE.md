# Phase 5 — Final implementation structure

This document supersedes the original Phase 5 dashboard-starter inventory. The final Stage 1–7 implementation includes the capabilities below. For the exact installation sequence, see `documentation/PHASE_5_GUIDE.md` and `README_DEPLOYMENT.md`.

## API

- `apps/api/app/api/v1/dashboard.py` — authenticated, typed dashboard endpoints for overview, reviews, review detail, hotspots, repositories and evaluations.
- `apps/api/app/api/v1/auth.py` — GitHub OAuth and signed HttpOnly session routes.
- `apps/api/app/api/v1/ci.py` — separate-secret-protected CI trigger and review status routes.
- `apps/api/app/database/models.py` — additive `PRReview` and `ReviewFinding` models.
- `apps/api/app/services/review_persistence.py` — redacted, idempotent best-effort finding persistence.
- `apps/api/alembic/` and `alembic.ini` — additive PR review/finding migration.

## Dashboard

- `apps/dashboard/src/App.tsx` — route-based ReviewOps shell and authenticated identity display.
- `apps/dashboard/src/pages/` — Overview, Pull request reviews, Review detail, Hotspots, Evaluations, Evaluation detail and Repositories.
- `apps/dashboard/src/lib/api.ts` — same-origin cookie-authenticated API client.
- `apps/dashboard/Dockerfile` — Node 26 LTS / npm ci frontend build and unprivileged Nginx runtime.
- `apps/dashboard/nginx.conf` — single-origin SPA/API reverse proxy and security headers.

## CI and deployment

- `.github/actions/ai-code-review/` — reusable composite GitHub Action.
- `.github/workflows/ai-code-review-example.yml` — same-repository PR example workflow.
- `docker-compose.yml` — API health check and dashboard healthy dependency while preserving postgres/redis services and named volumes.
- `scripts/prepare_dashboard_lock.ps1` — local lockfile generation and frontend verification.
- `scripts/package_release.py` and `scripts/scan_release.py` — clean ZIP creation and fail-closed content scan.

## Boundaries

Phase 1 webhook HMAC verification and duplicate-delivery protection remain on the original webhook path. The CI route calls the same review service rather than implementing a second review engine. Dashboard persistence does not rewrite benchmark metrics, review rules, prompts, critic logic or evidence validation. Production TLS termination, secret management, network restrictions, backups and monitoring remain deployment responsibilities.
