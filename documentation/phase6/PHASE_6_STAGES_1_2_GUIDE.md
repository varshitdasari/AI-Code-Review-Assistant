# Phase 6 — Combined Stages 1 + 2 Guide

**Project:** AI Code Review Assistant  
**Target:** Private company workspace  
**Package:** Combined Stage 1 + Stage 2 overlay

This package combines the Stage 1 workspace schema/security foundation with Stage 2 account onboarding and authentication. It is an overlay for the existing Phase 5 Stage 1–7 project. It is not a replacement for the project folder.

## 1. What is included

### Stage 1 — Workspace foundation

- Workspace, workspace user and membership tables.
- Revocable server-side sessions and invitation records.
- Recovery-code storage, repository permission foundation and workspace audit logs.
- Argon2id password hashing.
- Opaque token generation and SHA-256 token hashing.
- TOTP secret generation and AES-GCM encryption.
- Separate environment settings for bootstrap, TOTP encryption and workspace authentication signing.

### Stage 2 — Account onboarding and sign-in

- One-time first-owner bootstrap.
- Username/email + password login.
- Mandatory authenticator-app MFA enrollment for the owner and every invited member.
- Six-digit TOTP verification with replay protection.
- Ten one-time recovery codes, stored only as hashes; recovery-code use consumes the code.
- Hashed, short-lived, one-use MFA challenges.
- HttpOnly session cookie, server-side session record, CSRF token and logout.
- Password change with active-session rotation and revocation of other sessions.
- User session listing and revocation.
- Member invitations, resend, revoke and accept.
- Owner member deactivation with active session revocation.
- Workspace audit events for key onboarding and account actions.

### Not included yet

- Stage 3: full server-side role and repository-level permission enforcement across the existing dashboard, review, hotspot, evaluation and CI APIs.
- Stage 4: team chat, private messages, WebSocket delivery and online/offline presence.
- Stage 5: React login, onboarding, admin/member and chat interface.
- Stage 6: complete Phase 1–5 integration and production hardening.

The existing Phase 5 GitHub OAuth dashboard login remains intact. The new workspace authentication endpoints are added alongside it. Do not invite workers to use the existing dashboard until Stage 3 connects every protected resource to workspace membership and permissions.

## 2. Files in this overlay

New files:

- `apps/api/app/api/v1/workspace_auth.py`
- `apps/api/alembic/versions/20261207_02_workspace_identity.py`
- `apps/api/alembic/versions/20261207_03_workspace_auth_challenges.py`
- `apps/api/tests/test_phase6_workspace_security.py`
- `apps/api/tests/test_phase6_workspace_auth_security.py`
- `apps/api/tests/test_phase6_workspace_auth_contract.py`
- `scripts/phase6_bootstrap_owner.ps1`
- `documentation/phase6/PHASE_6_STAGES_1_2_GUIDE.md`

Changed files:

- `.env.example`
- `apps/api/app/config.py`
- `apps/api/app/database/models.py`
- `apps/api/app/services/workspace_security.py`
- `apps/api/app/main.py`

The Stage 1 migration creates the workspace identity tables. Stage 2 adds the one-time MFA challenge table using migration revision `20261207_03`, whose parent is `20261207_02`. Existing Phase 1–5 migrations and tables are not intentionally altered.

## 3. Before applying the package

1. Stop work in the project folder and make a full backup.
2. Back up the PostgreSQL database.
3. Extract the overlay ZIP to a temporary directory.
4. Review `PHASE_6_STAGES_1_2_MANIFEST.txt`.
5. Copy only the listed overlay files into the project, preserving their paths.
6. Do not copy or replace `.env`, `.git`, `secrets/`, database volumes or private keys.

Example PowerShell commands from the project directory:

```powershell
$project = "C:\Projects\ai-code-review-assistant"
$backup = "C:\Projects\ai-code-review-assistant-backup-before-phase6-stages-1-2"
Copy-Item -Path $project -Destination $backup -Recurse -Force
```

Database backup (run from the project directory; keep the resulting dump private):

```powershell
New-Item -ItemType Directory -Force -Path ".\backups" | Out-Null
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > ".\backups\before-phase6-stages-1-2.sql"
```

Extract and copy the overlay (update the ZIP path to your Downloads folder):

```powershell
$temp = "C:\Temp\phase6-stages-1-2"
New-Item -ItemType Directory -Force -Path $temp | Out-Null
Expand-Archive -Path "$HOME\Downloads\PHASE_6_STAGES_1_2_OVERLAY.zip" -DestinationPath $temp -Force
Get-Content "$temp\ai-code-review-assistant\PHASE_6_STAGES_1_2_MANIFEST.txt"
robocopy "$temp\ai-code-review-assistant" $project /E
```

`robocopy` can report exit codes 0–7 for successful copy/no-change variants. Review its output. Do not use `/MIR`; it could delete files in your real project.

## 4. Configure secrets

Do not reuse the GitHub webhook secret, GitHub App private key, Phase 5 dashboard session secret or CI trigger secret. Generate three different values in PowerShell:

```powershell
python -c "import secrets; print('WORKSPACE_BOOTSTRAP_TOKEN=' + secrets.token_urlsafe(48))"
python -c "import base64,secrets; print('WORKSPACE_ENCRYPTION_KEY=' + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
python -c "import secrets; print('WORKSPACE_AUTH_SECRET=' + secrets.token_urlsafe(48))"
```

Add the generated values to your existing `.env` file. Do not replace your existing `.env` with `.env.example`.

```dotenv
WORKSPACE_BOOTSTRAP_TOKEN=<unique one-time value>
WORKSPACE_ENCRYPTION_KEY=<unique URL-safe base64 32-byte key>
WORKSPACE_AUTH_SECRET=<different random signing secret, at least 32 characters>
WORKSPACE_SESSION_MINUTES=720
WORKSPACE_INVITATION_HOURS=72
WORKSPACE_PRESENCE_TTL_SECONDS=90
```

Back up `WORKSPACE_ENCRYPTION_KEY` securely. Losing it makes stored authenticator secrets impossible to decrypt. Do not commit `.env`, print these values in logs or paste them into chat.

## 5. Build and migrate

From `C:\Projects\ai-code-review-assistant`:

```powershell
docker compose build api
docker compose up -d postgres redis
docker compose ps
docker compose run --rm api python -m alembic -c alembic.ini upgrade head
docker compose up -d api dashboard
docker compose ps
```

Wait for PostgreSQL/Redis and then the API health check to report healthy. Do not run `docker compose down -v`, delete `postgres_data`, or reset the database.

The API startup path also calls SQLAlchemy `create_all()`. The new migrations use `CREATE TABLE IF NOT EXISTS` so they can be applied whether the application startup path has already created the corresponding tables or not. Alembic must still record the revisions with `upgrade head`.

## 6. Create the first owner

Run the bootstrap script from the project directory:

```powershell
.\scripts\phase6_bootstrap_owner.ps1 -ApiBaseUrl "http://localhost:8000"
```

It prompts for the one-time bootstrap token and owner password using secure prompts. Fill in the workspace name, owner username, email and display name. Passwords must be 12–128 characters and contain at least one letter and one number.

After the endpoint reports `created`:

1. Remove `WORKSPACE_BOOTSTRAP_TOKEN` from `.env`.
2. Restart the API: `docker compose up -d --force-recreate api`.
3. Keep `WORKSPACE_ENCRYPTION_KEY` and `WORKSPACE_AUTH_SECRET`; they are required for normal login.
4. Do not run bootstrap again. It is limited to the first workspace and owner.

The workspace slug is fixed to `company` for this first private deployment. The unique slug and one-owner-per-workspace database constraint protect the first-owner operation against duplicate requests.

## 7. Owner and employee authentication flow

All new endpoints use the base path `/api/v1/workspace-auth`.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/bootstrap` | Create the first workspace and owner; protected by `X-Workspace-Bootstrap-Token` |
| POST | `/login` | Verify username/email and password; returns a short-lived MFA ticket, not a session |
| POST | `/mfa/setup` | With `Authorization: Bearer <ticket>`, return the manual authenticator secret and `otpauth://` URI during first-time setup |
| POST | `/mfa/verify` | Verify TOTP or one-time recovery code and create a session |
| GET | `/me` | Return the signed-in user, workspace, role and session expiry |
| POST | `/logout` | Revoke the current session; requires CSRF header |
| POST | `/password/change` | Change password, revoke other sessions and rotate the current session; requires CSRF |
| GET | `/sessions` | List the user's active sessions |
| DELETE | `/sessions/{session_id}` | Revoke one of the user's own sessions; requires CSRF |
| POST | `/sessions/revoke-others` | Revoke all other sessions; requires CSRF |
| POST | `/mfa/recovery-codes/rotate` | Replace unused recovery codes after fresh TOTP verification; requires CSRF |
| GET | `/members` | List workspace members; owner/admin only |
| POST | `/invitations` | Create an invitation; owner/admin only; requires CSRF |
| GET | `/invitations` | List workspace invitations; owner/admin only |
| POST | `/invitations/{id}/resend` | Rotate a pending invitation token; requires CSRF |
| DELETE | `/invitations/{id}` | Revoke a pending invitation; requires CSRF |
| POST | `/invitations/accept` | Accept invitation and create employee account |
| POST | `/members/{user_id}/deactivate` | Owner-only deactivation and session revocation; requires CSRF |

### Login and MFA

1. Send `username_or_email` and `password` to `/login`.
2. The response says either `mfa_setup_required` or `mfa_required` and returns a 10-minute `mfa_ticket`.
3. Keep the ticket in memory only. Do not place it in `localStorage`, `sessionStorage`, URLs or logs.
4. For first-time enrollment, call `/mfa/setup` with `Authorization: Bearer <mfa_ticket>`. Add the returned secret manually to an authenticator app, or use the returned `otpauth_uri` in a trusted QR workflow.
5. Enter the current six-digit code and call `/mfa/verify` with the same bearer ticket.
6. On success, the API sets an HttpOnly session cookie and a readable CSRF cookie. The response also returns the CSRF token.
7. During initial MFA enrollment, ten recovery codes are returned once. Save them securely. Only hashes are stored by the server.

MFA tickets are single-use and expire. TOTP counters are protected against replay, and used recovery codes cannot be used again.

### Invitations

The owner or workspace admin sends `POST /invitations` with an email and role. The API returns a raw invitation token once; only its SHA-256 hash is stored. The application does not send email yet because no mail provider has been configured. Send the token to the intended employee through an approved private company channel. Never put it in a public issue or source repository.

The employee sends the invitation token, a unique username, display name and password to `/invitations/accept`. They then sign in and complete mandatory MFA enrollment. Invitation expiry defaults to 72 hours. Resending replaces the old token; revoking disables it.

### CSRF use

For every state-changing request that uses the workspace session cookie, send:

```http
X-CSRF-Token: <csrf_token>
```

The value is returned by `/mfa/verify` and `/password/change`, and it is also stored in the readable `workspace_csrf` cookie. The browser must send the HttpOnly `workspace_session` cookie automatically. The CSRF cookie alone is not authentication.

## 8. Test the new APIs with PowerShell

Keep a web session so PowerShell retains the HttpOnly cookies:

```powershell
$api = "http://localhost:8000"
$web = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$login = Invoke-RestMethod -Method Post -Uri "$api/api/v1/workspace-auth/login" `
  -WebSession $web -ContentType "application/json" `
  -Body (@{ username_or_email = "your-owner-username"; password = "your-owner-password" } | ConvertTo-Json)
$login.status
```

For initial setup, use the returned `$login.mfa_ticket`:

```powershell
$headers = @{ Authorization = "Bearer $($login.mfa_ticket)" }
$setup = Invoke-RestMethod -Method Post -Uri "$api/api/v1/workspace-auth/mfa/setup" -WebSession $web -Headers $headers
$setup.manual_secret
$setup.otpauth_uri
```

Add the secret to the authenticator app, then verify:

```powershell
$otp = Read-Host "Enter the current 6-digit authenticator code"
$verified = Invoke-RestMethod -Method Post -Uri "$api/api/v1/workspace-auth/mfa/verify" `
  -WebSession $web -Headers $headers -ContentType "application/json" `
  -Body (@{ code = $otp } | ConvertTo-Json)
$csrf = $verified.csrf_token
Invoke-RestMethod -Method Get -Uri "$api/api/v1/workspace-auth/me" -WebSession $web
```

For invitation creation:

```powershell
$invite = Invoke-RestMethod -Method Post -Uri "$api/api/v1/workspace-auth/invitations" `
  -WebSession $web -Headers @{ "X-CSRF-Token" = $csrf } -ContentType "application/json" `
  -Body (@{ email = "employee@company.example"; role = "reviewer" } | ConvertTo-Json)
$invite.invitation_token
```

Copy the invitation token securely for the employee. Avoid saving it in a script or transcript.

## 9. Security and compatibility notes

- Password hashes use Argon2id; raw passwords are never stored.
- Session, invitation, recovery-code and MFA-challenge tokens are stored only as hashes.
- TOTP secrets are encrypted using AES-GCM and a dedicated environment key.
- Session cookies are HttpOnly, SameSite=Lax and Secure in production.
- Cookie-authenticated state changes check a CSRF token.
- Password changes rotate the current session and revoke all other active sessions.
- Account login and MFA setup are throttled per process; put a shared reverse-proxy/WAF rate limit in front of multiple API replicas before production.
- Workspace Admin can invite Reviewer/Viewer accounts. Only the owner can invite another Workspace Admin or deactivate a member in this stage.
- The first implementation is for one private workspace. Some account identifiers are globally unique; multi-company tenant support needs a later deliberate schema review.
- Invitation tokens are returned to the admin; email delivery is not implemented.
- Do not expose the app to employees until Stage 3 has placed server-side membership and repository checks on all dashboard/review/CI endpoints. Hiding UI controls is not access control.
- The old Phase 5 GitHub OAuth route remains unchanged and can still be used by the existing dashboard. The new username/password endpoints do not yet replace that UI login.
- No code from the Phase 3 review prompt/critic/evidence pipeline, Phase 1–4 webhook logic or Phase 5 CI secret handling is intentionally changed.

## 10. Verification and known limits

The combined package verification report is `PHASE_6_STAGES_1_2_VERIFICATION.md`.

Before using the workspace with real employees, verify the database migration on a copy of the actual PostgreSQL database, run the full existing backend suite, build the Docker API image and test through the normal Compose/Nginx path. This runtime used for preparing the overlay did not have the project's declared `pgvector`, `psycopg` or `tree-sitter-language-pack` packages and did not have Docker/PostgreSQL available, so a real PostgreSQL migration and full Phase 1–5 regression run were not claimed here.
