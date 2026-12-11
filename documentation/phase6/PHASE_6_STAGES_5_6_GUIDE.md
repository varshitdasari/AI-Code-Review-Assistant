# Phase 6 — Stages 5 + 6: Workspace UI, Integration and Deployment Guide

This combined package completes the browser-facing private workspace and adds the final deployment/integration guardrails. It is an overlay for the Phase 6 Stages 1–4 project; it is not a replacement for the repository.

## What this package adds

### Stage 5 — Workspace dashboard

- Replaces the dashboard's old browser-side GitHub OAuth session gate with the database-backed workspace session (`workspace_session`) and MFA flow.
- First sign-in for the owner or a newly invited account requires authenticator-app enrollment; recovery codes are displayed once.
- Invitation acceptance screen, workspace identity chip and sign-out.
- Team chat with public/private channels, one-to-one and group DM support, persisted history, WebSocket message delivery and automatic reconnect through the existing backend.
- Owner/admin screen for invitations, member roles, account deactivation, repository grants, audit events and online/offline/last-seen presence.
- Security settings for password changes, MFA recovery-code rotation and session revocation.
- Viewer UI is read-only for chat. The API remains the authority for all permissions.
- Dashboard API helpers use same-origin cookies and add the `workspace_csrf` cookie value as `X-CSRF-Token` on state-changing calls. No workspace access token is stored in `localStorage` or `sessionStorage`.

### Stage 6 — Integration and deployment

- FastAPI lifespan startup replaces deprecated startup event hooks.
- `/health` is a liveness check; `/health/ready` verifies PostgreSQL and Redis before the dashboard/API is considered ready.
- Docker Compose adds init processes, `no-new-privileges`, bounded JSON logs and loopback-only published ports. Existing service names and named volumes are retained.
- Nginx proxies API and WebSocket requests on the dashboard origin, rate-limits the two sensitive workspace login/MFA endpoints and retains security headers.
- A PowerShell PostgreSQL backup helper is added.
- Packaging and verification documents describe checks that must be completed in your environment.

## Important security boundaries

1. The workspace account is separate from the GitHub App installation identity. Do not put GitHub App private keys, OAuth tokens, bootstrap credentials, MFA secrets, recovery codes or the database password in frontend variables or source files.
2. The owner bootstrap token is one-time setup material. After successfully creating the owner, remove `WORKSPACE_BOOTSTRAP_TOKEN` from `.env` (or set it to an unusable value) and restart the API.
3. Private-channel and DM history is visible only to the channel participants under the Stage 3/4 API checks. Workspace administrators can manage membership and view presence/audit records; the admin UI does not expose private DM contents.
4. Online means an authenticated WebSocket heartbeat is active. Offline can mean closed browser, lost network, expired session or disconnected device; it is not employee activity monitoring.
5. Dashboard, API, PostgreSQL and Redis ports in Compose are published on loopback only. For remote access, put a TLS-terminating reverse proxy in front of the dashboard and route `/api/` and `/ws/` through the same origin. Do not expose PostgreSQL or Redis to the public internet.
6. `DASHBOARD_URL` must exactly match the browser-visible scheme, host and port. Local default is `http://localhost:3000`; opening the UI as `http://127.0.0.1:3000` will fail the WebSocket Origin comparison unless the setting is changed to that origin too.
7. Invite creation returns a single-use invitation token. This implementation displays a link for an administrator to share securely; it does not send invitation email automatically.
8. Database backups contain source-control review data, team metadata and private chat content. Store backup files with restricted access and test restores before relying on them.

## Before you start

- Confirm the Phase 6 Stages 1–4 files are already applied and their migrations have been run.
- Close any local editor/build process that may overwrite project files.
- Start Docker Desktop.
- Use the project root: `C:\Projects\ai-code-review-assistant`.
- Make a code backup (Git commit or a complete copy of the project folder) and a database backup. Do not run `docker compose down -v`; that deletes named volumes.

## Step 1 — Back up the current database

Open PowerShell:

```powershell
cd C:\Projects\ai-code-review-assistant
.\scripts\backup_workspace.ps1
```

The script writes a PostgreSQL custom-format dump into `backups\`. Keep that directory private and outside any deployed web root. Back up your source tree separately.

## Step 2 — Apply the overlay

1. Extract `PHASE_6_STAGES_5_6_OVERLAY.zip` into a temporary folder.
2. Open the extracted `ai-code-review-assistant` directory.
3. Copy/merge its contents into `C:\Projects\ai-code-review-assistant`, preserving folder structure.
4. When Windows asks whether to replace changed files, choose to replace those listed in the manifest. Do not delete unrelated files.
5. Do not replace the whole project directory with the overlay ZIP.

The full-source ZIP is provided for a clean reference copy. For an existing working checkout, use the overlay ZIP.

## Step 3 — Check `.env`

Use your existing `.env`; do not overwrite it with `.env.example`. Confirm these settings exist and are unique:

```dotenv
ENVIRONMENT=development
DASHBOARD_URL=http://localhost:3000
WORKSPACE_BOOTSTRAP_TOKEN=YOUR_ONE_TIME_RANDOM_TOKEN_AT_LEAST_32_CHARS
WORKSPACE_ENCRYPTION_KEY=YOUR_URLSAFE_BASE64_32_BYTE_KEY
WORKSPACE_AUTH_SECRET=YOUR_DIFFERENT_RANDOM_SECRET_AT_LEAST_32_CHARS
WORKSPACE_SESSION_MINUTES=720
WORKSPACE_INVITATION_HOURS=72
WORKSPACE_PRESENCE_TTL_SECONDS=90
```

Generate random values locally. Example PowerShell for a one-time bootstrap token and a separate auth secret:

```powershell
[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(48)).TrimEnd('=').Replace('+','-').Replace('/','_')
[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(48)).TrimEnd('=').Replace('+','-').Replace('/','_')
```

For `WORKSPACE_ENCRYPTION_KEY`, generate a Fernet-compatible URL-safe Base64 encoding of exactly 32 random bytes:

```powershell
$bytes = [byte[]]::new(32)
[Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
[Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
```

Use a different value for each secret. Keep the bootstrap token temporarily; remove it after owner creation. Never commit `.env`.

## Step 4 — Create the dashboard lockfile and run frontend checks

The dashboard Dockerfile uses `npm ci`, which requires a real `apps/dashboard/package-lock.json`. Do not create a fake lockfile or skip lockfile generation.

Run this from the project root on a machine with npm registry access:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\prepare_dashboard_lock.ps1
```

This generates the lockfile only if missing, installs the exact lockfile dependency tree, and runs the frontend tests and production build. Commit `apps/dashboard/package-lock.json` to your private source repository.

If the command fails because the npm registry is unavailable, fix network/proxy access and rerun it before building the dashboard image.

## Step 5 — Build and start supporting services

```powershell
docker compose build api
docker compose up -d postgres redis
```

Wait until PostgreSQL and Redis are healthy:

```powershell
docker compose ps
```

Then verify the schema is current (Stage 5/6 do not add a new database migration):

```powershell
docker compose run --rm api alembic upgrade head
```

The latest Phase 6 migration from Stages 3/4 is `20261207_04_workspace_access_chat`. Do not stamp migrations manually if Alembic reports an error; inspect the migration output first.

## Step 6 — Create the first workspace owner (only if not already created)

If you already created the workspace owner while completing Stages 1/2, **skip this entire step**. Do not run the bootstrap script again for an existing workspace.

Only for a fresh database/workspace with no owner account yet, make the API reachable on `http://localhost:8000` and run:

```powershell
.\scripts\phase6_bootstrap_owner.ps1
```

The script securely prompts for the workspace name, owner username/email/display name, one-time bootstrap token and owner password. The backend requires a password of at least 12 characters.

After the API confirms owner creation:

1. Remove `WORKSPACE_BOOTSTRAP_TOKEN` from `.env`.
2. Restart the API so the bootstrap endpoint is disabled:

```powershell
docker compose up -d --force-recreate api
```

Do not share the bootstrap token or owner password in chat, tickets or screenshots.

## Step 7 — Start the complete application

Make sure the lockfile exists, then run:

```powershell
docker compose up -d --build
```

Check service status and logs:

```powershell
docker compose ps
docker compose logs --tail=150 api
docker compose logs --tail=100 dashboard
```

Readiness should return HTTP 200 and `{"status":"ready"}` when both PostgreSQL and Redis are reachable:

```powershell
Invoke-RestMethod http://localhost:8000/health/ready
```

Open the dashboard at `http://localhost:3000` (use exactly this hostname so it matches `DASHBOARD_URL`).

## Step 8 — First login and team setup

1. Sign in with the owner username/email and password created in Step 6.
2. The first login asks you to enroll an authenticator app. Enter the current six-digit TOTP code from the app.
3. Save the recovery codes in an approved password manager or other protected company storage. They are shown once.
4. Open **Team & access** and invite a teammate by email, selecting a role.
5. Copy the single-use invitation link and share it privately with the intended employee. The employee sets a username/password, then completes MFA at first login.
6. Assign explicit repository permissions to Reviewer and Viewer accounts. UI navigation is not a security boundary; API permission checks remain authoritative.
7. Open **Team chat**. Public channels, private channels and direct conversations use the existing workspace-scoped chat APIs.
8. The **Team presence** panel refreshes every 10 seconds. Online status uses active authenticated WebSocket heartbeats; last-seen time is based on the account's most recent workspace session activity.
9. Use **Security settings** to change password, rotate recovery codes and revoke sessions.

## Step 9 — Production deployment requirements

Do not set `ENVIRONMENT=production` on plain HTTP. Production cookies are marked Secure and will not be sent over plain HTTP.

For production:

- Terminate TLS at a maintained reverse proxy/load balancer and forward the browser-facing origin to the dashboard container on `127.0.0.1:3000`.
- Proxy `/api/` to the API and `/ws/` as WebSocket upgrade traffic through the same public origin.
- Set `DASHBOARD_URL` to the exact public HTTPS origin, for example `https://reviews.example.com`, with no trailing path.
- Set `ENVIRONMENT=production` and use fresh, high-entropy secrets in the production secret manager.
- Keep API/Postgres/Redis ports inaccessible from the public internet. If GitHub webhooks need access, route only the webhook endpoint through the reverse proxy/tunnel.
- Restrict administrator access, protect invitation links, keep dependency images patched and review logs for secret leakage.
- Back up Postgres routinely and test restores. The named `postgres_data` volume is preserved by normal `docker compose down`; never use `down -v` unless intentionally deleting data.

## Step 10 — Acceptance tests

Run focused backend tests in the API container (the exact list may include local project test names):

```powershell
docker compose run --rm api pytest apps/api/tests/test_phase6_access_chat_contract.py -q
docker compose run --rm api pytest apps/api/tests/test_dashboard_persistence_api.py -q
```

Run the full backend suite:

```powershell
docker compose run --rm api pytest apps/api/tests -q
```

Run the dashboard checks (the lockfile script already runs these; rerun after changes):

```powershell
cd apps\dashboard
npm test
npm run build
cd ..\..
```

Manual acceptance checklist:

- Owner can sign in with password + TOTP; an invalid code is rejected.
- Viewer/reviewer/admin accounts can sign in and only access data authorized for their role/repository.
- Invitation links work once, expire and are revocable/resendable.
- Member role changes and repository grants are enforced by the API.
- Public/private channels and DMs list only conversations available to the current user.
- A message from one signed-in browser appears in another participant's browser; message history remains after reconnect/restart.
- Viewer can read but cannot send chat messages.
- Admin presence shows online/offline and last-seen status; closing a browser eventually changes its presence to offline after the TTL.
- Private messages are visible to their participants, not to administrators merely because they are administrators.
- Password change revokes other sessions; manually revoking a session blocks it on the next request.
- Existing GitHub webhook signature verification, duplicate-delivery protection, PR comments, indexing, benchmark tests and CI Action continue to pass.

## Troubleshooting

- **Login reports authentication is not configured:** check `WORKSPACE_AUTH_SECRET` and `WORKSPACE_ENCRYPTION_KEY`, then restart the API.
- **First owner bootstrap says setup is disabled:** check the bootstrap token exists in `.env` and is at least 32 characters. Remove it only after setup succeeds.
- **Browser is stuck at sign-in after MFA:** inspect the API response and browser network tab for `/api/v1/workspace-auth/me`; check that dashboard and API use the same origin through Nginx and that cookies are enabled.
- **WebSocket immediately closes:** ensure the browser origin exactly matches `DASHBOARD_URL`, cookies are included, and `/ws/` is proxied with Upgrade headers.
- **Presence is unavailable:** check Redis health and `docker compose logs redis api`.
- **Messages save but do not appear live:** confirm Redis connectivity and `/ws/` reverse proxy; durable history can still be fetched over HTTP.
- **Dashboard Docker build says package-lock.json missing:** run `scripts/prepare_dashboard_lock.ps1` on a system that can reach npm.
- **Dashboard API returns 401/403:** confirm the workspace session is valid, browser cookies were included, and write requests carry the `workspace_csrf` header. Do not solve this by disabling authentication or CSRF.

## Files changed

See `PHASE_6_STAGES_5_6_MANIFEST.txt` for the overlay manifest. Stage 5/6 does not add a migration; it consumes the schema introduced in Stage 3/4.
