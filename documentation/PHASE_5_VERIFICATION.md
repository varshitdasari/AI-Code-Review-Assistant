# Phase 5 — Final verification checklist

Run from `C:\Projects\ai-code-review-assistant` after applying Stages 1–7 and configuring the local `.env` and GitHub App private key.

## 1. Release package scan

```powershell
python scripts/scan_release.py "$env:TEMP\ai-code-review-assistant-phase5-final.zip"
```

The scanner must return `RELEASE SCAN PASSED`. It fails for `.env`/private environment files, `.git`, `secrets/`, `*.pem`, `models.json`, `node_modules`, `dist`, Python caches/bytecode, and likely credential strings. `.env.example` is allowed because it contains placeholders only.

To produce a clean source archive:

```powershell
python scripts/package_release.py --source . --output "$env:TEMP\ai-code-review-assistant-phase5-final.zip"
```

## 2. Dashboard lockfile, tests and production build

The dashboard source snapshot did not contain `package-lock.json`. Generate it once on a machine with access to the npm registry, verify tests/build, and commit the resulting lockfile:

```powershell
.\scripts\prepare_dashboard_lock.ps1
```

Equivalent commands:

```powershell
Set-Location apps\dashboard
npm install --package-lock-only --ignore-scripts --no-audit --no-fund
npm ci --no-audit --no-fund
npm run test
npm run build
Set-Location ..\..
```

Do not edit `package.json` or the lockfile by hand to silence npm errors. `npm ci` must succeed from the committed lockfile.

## 3. Backend tests

```powershell
$env:PYTHONPATH = "apps/api;packages"
python -m pytest apps/api/tests/test_phase5_auth_ci.py -q
python -m pytest apps/api/tests/test_review_persistence.py apps/api/tests/test_review_persistence_hook.py apps/api/tests/test_dashboard_persistence_api.py apps/api/tests/test_dashboard_api.py -q
python -m pytest apps/api/tests/test_benchmark_*.py -q
python -m pytest -q
```

The final command is the full Phase 1–4 plus Phase 5 backend regression suite. All project dependencies must be installed; a dependency collection error is a failed verification, not a passing test run.

## 4. Compose and Docker

```powershell
docker compose config
docker compose build api dashboard
docker compose up -d api dashboard
docker compose ps
Invoke-RestMethod http://localhost:8000/health
Invoke-WebRequest http://localhost:3000 -UseBasicParsing
```

Wait until `api` and `dashboard` report `healthy`. The API health check polls `/health`; dashboard startup is conditioned on API health. The dashboard is served on host port 3000 and container port 8080. Confirm the dashboard runtime user is non-root:

```powershell
docker compose exec dashboard id
```

## 5. Migration and database safety

```powershell
docker compose exec api python -m alembic -c alembic.ini upgrade head
docker compose exec api python -m alembic -c alembic.ini current
```

Check that `pr_reviews`, `review_findings`, and `alembic_version` exist and that existing Phase 1/2 tables and data remain present. Do not run `docker compose down -v`.

## 6. Browser and authentication checks

- Visit `http://localhost:3000` and sign in with an allowlisted GitHub account.
- Confirm `/api/v1/auth/me` returns the expected account metadata.
- Confirm `/api/v1/dashboard/overview` returns 401 without a session.
- Confirm a signed-in dashboard can load Overview, Pull request reviews, Review detail, Hotspots, Evaluations, Evaluation detail and Repositories.
- Confirm logout invalidates the browser session.
- In production configuration, confirm the session cookie is HttpOnly, SameSite=Lax and Secure.
- Confirm no OAuth client secret, CI trigger secret, session token or API token is embedded in built frontend assets.

## 7. Real CI and GitHub end-to-end acceptance

Use a controlled test repository and an actual open PR. Do not expose repository secrets to fork-controlled workflows.

- Confirm the GitHub App is installed and has the permissions needed by the existing review service.
- Confirm the GitHub-hosted runner can reach the configured HTTPS API URL.
- Run the example Action against an allowed same-repository PR.
- Confirm CI trigger authentication succeeds, the PR head SHA is verified and the status poll reaches a terminal state.
- Confirm a repeat trigger for the same repository/PR/SHA reuses the review.
- Confirm the webhook and CI paths do not create duplicate reviews/comments for the same commit.
- Confirm persisted findings match accepted review findings and published GitHub comments.
- Confirm a new finding changes the corresponding hotspot and overview aggregates.
- Confirm a new Phase 4 report appears in Evaluations and a run with a failure rate above 10% is marked invalid.

## 8. Acceptance decision

Phase 5 is complete only after the full backend suite, frontend tests, TypeScript/Vite production build, `docker compose config`, both Docker builds, migration check, release scan, browser authentication checks and real same-repository PR end-to-end checks pass. Record any skipped check as **not verified**; do not mark the release complete based on syntax checks alone.
