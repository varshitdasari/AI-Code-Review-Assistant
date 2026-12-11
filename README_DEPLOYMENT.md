# Deployment and operations guide

This guide covers the Phase 5 local Docker Compose deployment. It is a development/single-host baseline, not a complete managed production platform.

## 1. Prerequisites

- Docker Desktop with Docker Compose v2.
- Python 3.12+ for local tests and release scripts.
- Node.js 26 LTS and npm for the dashboard lockfile/test workflow.
- A GitHub App installed on the repositories to be reviewed.
- A GitHub OAuth App for dashboard login.

Node.js 26 is the Active LTS release line for this project baseline. Use the supported `node:26-alpine` official image in the frontend build stage. The Nginx runtime uses `nginx/nginx-unprivileged:1.31-alpine`, which listens on 8080 and runs as a non-root user. See the official [Node.js release schedule](https://github.com/nodejs/Release) and [Node Docker image tags](https://hub.docker.com/_/node).

## 2. Preserve the existing project and data

Create a backup outside the repository before applying updates. Never replace the active `.env`, GitHub App private key or local benchmark model configuration with files from a ZIP. Never run `docker compose down -v`; it removes named volumes, including `postgres_data`.

The Compose file preserves `api`, `dashboard`, `postgres`, and `redis` and the named `postgres_data` and `tree_sitter_cache` volumes. It adds an API HTTP health check and makes dashboard startup wait for API health.

## 3. Environment and secret setup

Create `.env` from `.env.example` once, then keep it local and merge future placeholders without overwriting working credentials. Keep the GitHub App private key at `secrets/github-app-private-key.pem` unless `GITHUB_PRIVATE_KEY_PATH` is configured to a different mounted path.

Required values include:

- PostgreSQL: `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DATABASE_URL`.
- GitHub App/webhook: `GITHUB_APP_ID`, `GITHUB_PRIVATE_KEY_PATH`, `GITHUB_WEBHOOK_SECRET`.
- OAuth: `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`, `GITHUB_OAUTH_REDIRECT_URI`, `DASHBOARD_SESSION_SECRET`, `DASHBOARD_URL`.
- Access allowlist: at least one of `DASHBOARD_ALLOWED_GITHUB_USERS` or `DASHBOARD_ALLOWED_GITHUB_ORGS`.
- CI trigger: a separate `CI_TRIGGER_SECRET`; keep `CI_ALLOW_FORKS=false` unless explicitly reviewed.
- Optional LLM/benchmark provider credentials only when those features are enabled.

Generate different high-entropy values for `DASHBOARD_SESSION_SECRET` and `CI_TRIGGER_SECRET`:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Do not put credentials in `VITE_*`, source files, workflow YAML, issue comments or logs. The dashboard bundle must contain no server-side secrets.

## 4. Generate the dashboard lockfile

The source archive does not carry a generated `package-lock.json`. Generate it on your computer once, with internet access to the npm registry, using:

```powershell
.\scripts\prepare_dashboard_lock.ps1
```

This creates the lockfile if missing, runs `npm ci`, runs the frontend tests and builds the production bundle. Review and commit `apps/dashboard/package-lock.json`. The Dockerfile intentionally uses `npm ci`; do not replace it with `npm install` inside the image.

## 5. Build and start

From the project root:

```powershell
docker compose config
docker compose build api dashboard
docker compose up -d api dashboard
docker compose ps
```

Expected browser address: `http://localhost:3000`. The container serves Nginx on 8080; Compose maps host 3000 to container 8080. The API health check uses `GET /health`; dashboard startup waits until the API is healthy.

Verify:

```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-WebRequest http://localhost:3000 -UseBasicParsing
docker compose logs --tail 100 api
docker compose logs --tail 100 dashboard
docker compose exec dashboard id
```

The dashboard process should run as a non-root user.

## 6. Apply the additive database migration

The API startup currently creates missing ORM tables as part of the local boot flow. The Alembic migration creates only `pr_reviews` and `review_findings` (and their indexes) if absent, then records the migration version. It does not drop or replace Phase 1/2 tables.

After the API and PostgreSQL are healthy:

```powershell
docker compose exec api python -m alembic -c alembic.ini upgrade head
docker compose exec api python -m alembic -c alembic.ini current
```

Inspect that `pr_reviews`, `review_findings`, and `alembic_version` exist. Confirm existing repository, file, chunk, symbol, import, reference and audit tables remain present. Back up the database before any production migration.

## 7. GitHub OAuth and webhook configuration

For local development, configure the OAuth App callback exactly as:

```text
http://localhost:8000/api/v1/auth/github/callback
```

Set `DASHBOARD_URL=http://localhost:3000`. Configure one or more allowed GitHub users/orgs. Empty allowlists deny login. In production, use HTTPS callback/dashboard URLs and `ENVIRONMENT=production`; the API marks the session cookie Secure.

Keep the existing GitHub App webhook URL and webhook secret configuration unchanged. Phase 5 does not replace webhook HMAC verification or delivery de-duplication.

## 8. GitHub Actions CI integration

Add the same `CI_TRIGGER_SECRET` to the API environment and repository Actions secrets. Set repository variable `AI_REVIEW_API_URL` to the API base URL reachable by the GitHub-hosted runner (no trailing slash). A runner cannot reach the developer workstation via its own `localhost`.

The example workflow skips fork PRs. Do not switch it to `pull_request_target` to make secrets available to untrusted PR code. Keep CI trigger secrets separate from GitHub App/OAuth/webhook/API credentials.

## 9. Release packaging and scanning

Create a ZIP outside the source tree and scan it:

```powershell
python scripts/package_release.py --source . --output "$env:TEMP\ai-code-review-assistant-phase5-release.zip"
python scripts/scan_release.py "$env:TEMP\ai-code-review-assistant-phase5-release.zip"
```

The packager excludes local secrets, private keys, model configuration, dependencies, build output, caches and generated benchmark reports. The scanner fails if forbidden paths or likely credential strings are found. `.env.example` is permitted and must contain placeholders only.

## 10. Logs, backup and recovery

View service state and logs:

```powershell
docker compose ps
docker compose logs --tail 200 api
docker compose logs --tail 100 dashboard
docker compose logs --tail 100 postgres
docker compose logs --tail 100 redis
```

Back up PostgreSQL before an upgrade. For a local PowerShell backup, replace the database/user values with the values from your local `.env` without putting the password directly on the command line:

```powershell
$BackupFile = "$env:USERPROFILE\ai-code-review-backup-$(Get-Date -Format yyyyMMdd-HHmmss).sql"
docker compose exec -T postgres pg_dump -U reviewer -d code_review | Set-Content -Encoding utf8 $BackupFile
```

For a restore, stop API writes, use `psql` against a separately verified target database, and validate the restored schema before restarting. Test backup restoration before relying on it.

## 11. Production considerations

Before exposing this stack publicly:

- Put the dashboard/API behind HTTPS and configure OAuth URLs for the public HTTPS hosts.
- Restrict direct network access to PostgreSQL and Redis; do not expose their ports publicly.
- Inject secrets through a secret manager or protected runtime environment rather than copying `.env` onto a server image.
- Establish routine database backup, restore drills, monitoring, alerting, retention and dependency/image update procedures.
- Review GitHub App permissions, OAuth allowlists, CI secret handling, rate limits and fork PR policy.
- Configure trusted proxy headers at the TLS termination layer; do not trust arbitrary forwarded headers from the public internet.

The shipped Compose file is intended for local and controlled single-host development. Completing the local verification checklist is necessary, but it is not equivalent to a production security review.
