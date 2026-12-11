# Phase 5 — Stages 5 + 6 Installation and Build Guide

This package adds **GitHub OAuth dashboard authentication** and the **CI trigger endpoint + reusable GitHub Action** on top of the Stage 1–4 project. It is an overlay: merge these files into the existing repository. Do not replace your complete project folder with a partial package.

## 1. What Stage 5 adds

- GitHub OAuth login and callback at `/api/v1/auth/github/login` and `/api/v1/auth/github/callback`.
- CSRF state signed by `DASHBOARD_SESSION_SECRET` and stored in a short-lived, HttpOnly, SameSite=Lax cookie.
- An eight-hour signed, HttpOnly, SameSite=Lax dashboard session cookie. `Secure` is enabled when `ENVIRONMENT=production`.
- `GET /api/v1/auth/me` and `POST /api/v1/auth/logout`.
- Allowlisting by `DASHBOARD_ALLOWED_GITHUB_USERS` and/or `DASHBOARD_ALLOWED_GITHUB_ORGS`. When both are empty, access is denied.
- Every `/api/v1/dashboard/*` endpoint now requires a valid session. `X-API-Key` fallback is accepted only when `ENVIRONMENT=development`; it is not accepted in production.
- Frontend API calls use same-origin cookies with `credentials: include`. API keys and session tokens are not stored in `sessionStorage` or embedded in `VITE_*` variables.
- Nginx sends CSP, X-Content-Type-Options, X-Frame-Options, Referrer-Policy, and Permissions-Policy headers.

## 2. What Stage 6 adds

- `POST /api/v1/ci/review`, protected by a separate `Authorization: Bearer <CI_TRIGGER_SECRET>` value and a constant-time comparison.
- Strict validation for `owner/repository`, positive pull request number, and a 40-character commit SHA.
- GitHub preflight checks: the GitHub App is installed, the pull request is open, the current PR head SHA exactly matches the request, and the PR targets the requested repository.
- Fork pull requests are rejected by default. The optional `CI_ALLOW_FORKS=true` setting must be enabled deliberately.
- A persisted `processing` review is created and the existing `review_pull_request` service runs as a FastAPI background task. Webhook processing and webhook signature/delivery checks are not bypassed or modified.
- Same repository + PR number + head SHA requests reuse the existing review record, including a review already created by the webhook path.
- `GET /api/v1/ci/review/{review_id}` exposes status and finding counts for polling.
- A composite Action at `.github/actions/ai-code-review` and an example workflow at `.github/workflows/ai-code-review-example.yml`.
- The Action masks the secret, uses minimal read-only workflow permissions, polls the status endpoint, and supports `fail-on-severity` (`none`, `critical`, `high`, `medium`, `low`).

## 3. Backup and overlay installation (Windows PowerShell)

Open PowerShell in your project root:

```powershell
cd C:\Projects\ai-code-review-assistant
$backup = "C:\Projects\ai-code-review-assistant-backup-before-phase5-stages5-6"
Copy-Item -Path . -Destination $backup -Recurse -Force
```

Download `PHASE_5_STAGES_5_6_OVERLAY.zip` and extract it into the project root. If Windows prompts about replacing files, the overlay contains only Stage 5/6 files that are meant to be updated (API config/router wiring, dashboard auth UI/API, and Nginx configuration). Review the file list before accepting any overwrite.

Do **not** run `docker compose down -v`. It can delete the existing PostgreSQL volume.

## 4. Configure GitHub OAuth

Create a GitHub OAuth App in GitHub Settings → Developer settings → OAuth Apps.

Set:

- **Homepage URL:** `http://localhost:3000` for local development.
- **Authorization callback URL:** `http://localhost:8000/api/v1/auth/github/callback` for local development.

For a hosted deployment, use the public HTTPS dashboard/API host in both values. The callback URL must exactly match `GITHUB_OAUTH_REDIRECT_URI`.

Copy the OAuth App client ID and client secret into the API `.env` file. Do not put them in frontend variables.

Add or update these values in `.env` (keep your existing database, GitHub App, webhook, and LLM settings):

```dotenv
ENVIRONMENT=development
GITHUB_OAUTH_CLIENT_ID=your-oauth-app-client-id
GITHUB_OAUTH_CLIENT_SECRET=your-oauth-app-client-secret
GITHUB_OAUTH_REDIRECT_URI=http://localhost:8000/api/v1/auth/github/callback
DASHBOARD_URL=http://localhost:3000
DASHBOARD_SESSION_SECRET=PASTE_A_RANDOM_SECRET_AT_LEAST_32_CHARACTERS_LONG
DASHBOARD_ALLOWED_GITHUB_USERS=your-github-login
DASHBOARD_ALLOWED_GITHUB_ORGS=
```

Generate a session secret in PowerShell (run this independently from the CI secret generation below):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

The allowlist fields are comma-separated. Configure at least one of them. A user receives access when their GitHub login matches the user allowlist **or** they belong to one of the configured organization allowlist entries. If neither is configured, all sign-ins are denied.

For production, set `ENVIRONMENT=production`, use HTTPS URLs, and keep the session secret private. The browser cookie will then be marked `Secure`.

## 5. Configure the separate CI trigger secret

Generate a second, different random secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Add it to `.env`:

```dotenv
CI_TRIGGER_SECRET=PASTE_A_DIFFERENT_RANDOM_SECRET_HERE
CI_ALLOW_FORKS=false
```

Add the **same CI secret value** to GitHub repository Settings → Secrets and variables → Actions → New repository secret:

- Name: `CI_TRIGGER_SECRET`
- Value: the value configured in the API `.env`

Add an Actions repository variable:

- Name: `AI_REVIEW_API_URL`
- Value: `http://localhost:8000` only for a runner that can reach your local API; otherwise use the API's public HTTPS base URL.

The GitHub-hosted runner must be able to reach the API. `localhost` on GitHub-hosted runners refers to the runner, not your development PC.

Keep the CI secret separate from `API_ACCESS_TOKEN`, `GITHUB_WEBHOOK_SECRET`, and `DASHBOARD_SESSION_SECRET`. Never commit `.env` or paste secrets into issues, screenshots, workflow logs, or frontend code.

## 6. GitHub App permissions and installation

The API uses the existing GitHub App installation to read PR files and publish review comments. Confirm that the App is installed for the target repository and has the permissions already required by the existing review workflow (read repository contents and pull requests; permission to create PR review comments). The CI Action itself uses only `contents: read` and `pull-requests: read`; the GitHub App performs the review/comment work server-side.

The API preflight requires the PR to be open and its current head SHA to match the submitted SHA. By default it rejects fork PRs. GitHub does not pass repository secrets to ordinary `pull_request` workflows triggered from forks. Do not use `pull_request_target` to expose secrets to fork-controlled code. Only change `CI_ALLOW_FORKS` after reviewing the security and installation implications for your environment.

## 7. Build and restart

After updating `.env`, run from the project root:

```powershell
cd C:\Projects\ai-code-review-assistant
docker compose config
docker compose up -d --build api dashboard
docker compose ps
```

Inspect logs without printing secret values:

```powershell
docker compose logs --tail 100 api
docker compose logs --tail 100 dashboard
```

Do not use `docker compose down -v`.

## 8. Verify OAuth login

Open `http://localhost:3000`. The dashboard should show **Sign in with GitHub**. After authorizing the OAuth App with an allowlisted account, the browser should return to the ReviewOps dashboard and show the signed-in GitHub identity in the top bar.

Test the current-user endpoint while signed in by opening browser developer tools → Network and confirming:

- `GET /api/v1/auth/me` returns the GitHub login/name/avatar fields.
- Requests to `/api/v1/dashboard/overview` and the other dashboard endpoints include the cookie automatically.
- The cookie is `HttpOnly` and `SameSite=Lax`; in production it is also `Secure`.
- Signing out calls `POST /api/v1/auth/logout` and returns the dashboard to the GitHub sign-in page.

Without a session, `/api/v1/dashboard/overview` should return HTTP 401. In development only, a valid `X-API-Key` can still be used by local scripts; in production it must return 401 even if the old API key is sent.

## 9. Enable the example GitHub Action

The overlay includes:

- `.github/actions/ai-code-review/action.yml`
- `.github/actions/ai-code-review/README.md`
- `.github/workflows/ai-code-review-example.yml`

GitHub automatically runs workflow YAML files inside `.github/workflows`. Review and commit the example workflow when you are ready to enable it. The workflow runs for opened, reopened, and synchronized pull requests within the same repository. Fork PRs are skipped by the example workflow.

The action:

1. Sends repository, pull number and the PR head SHA to the protected CI endpoint.
2. Receives HTTP 202 with a persisted `review_id`.
3. Polls `GET /api/v1/ci/review/{review_id}` until the status is `processed`, `partial`, or `failed`.
4. Fails the workflow when processing fails or when the configured `fail-on-severity` threshold is reached.

## 10. API request examples

The body must identify the exact current pull-request head SHA:

```json
{
  "repository": "owner/repository",
  "pull_number": 42,
  "head_sha": "0123456789abcdef0123456789abcdef01234567"
}
```

Use the `CI_TRIGGER_SECRET` from your local secret manager or environment, not a literal value in a command history:

```powershell
$headers = @{ Authorization = "Bearer $env:CI_TRIGGER_SECRET" }
$body = @{
  repository = "owner/repository"
  pull_number = 42
  head_sha = "0123456789abcdef0123456789abcdef01234567"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "https://YOUR_API_HOST/api/v1/ci/review" -Headers $headers -ContentType "application/json" -Body $body
```

The response includes `review_id`, `status`, `head_sha`, and `duplicate`. Poll it with:

```powershell
Invoke-RestMethod -Uri "https://YOUR_API_HOST/api/v1/ci/review/REVIEW_ID" -Headers $headers
```

Do not run the sample with a placeholder repository or SHA; GitHub must be able to confirm the actual open PR.

## 11. Verification commands

Backend tests (run in the same Python environment used by the API):

```powershell
$env:PYTHONPATH = "apps/api;packages"
python -m pytest apps/api/tests/test_phase5_auth_ci.py -q
python -m pytest -q
```

Frontend tests and production bundle:

```powershell
.\scripts\prepare_dashboard_lock.ps1
```

The final Stage 7 dashboard image requires a committed `apps/dashboard/package-lock.json` and installs with `npm ci`. See `PHASE_5_STAGES_7_GUIDE.md`; do not use `npm install` inside the Docker image.

Validate Docker Compose and image builds:

```powershell
docker compose config
docker compose build api dashboard
```

Validate the action and example workflow YAML in your repo. If you have `actionlint` installed:

```powershell
actionlint .github/workflows/ai-code-review-example.yml
```

Otherwise, use a YAML parser for syntax validation and verify the workflow once on a non-production test PR.

## 12. Operational limitations to understand

- OAuth sessions are signed self-contained cookies. Logout deletes the browser cookie; there is no central session-revocation database in this stage.
- OAuth and CI rate limits are in-process. They protect a single API process but are not a distributed quota across multiple replicas. Put an additional rate limit at the public reverse proxy/load balancer before scaling out.
- CI work uses FastAPI background tasks in the API process. A process/container restart during a review can interrupt that in-process task; a durable queue is a later production-hardening improvement.
- The example workflow intentionally skips forks. Fork support requires an explicit server setting and a workflow/secrets design that does not expose secrets to untrusted fork code.
- No frontend `VITE_*` variable is used for secrets. OAuth client secret, session signing secret, and CI trigger secret stay server-side.
