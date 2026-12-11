# Phase 6 — Private Company Workspace

## Objective

Add a private multi-user company workspace around the existing AI Code Review Assistant. The owner invites employees, manages access, enforces MFA and supports team collaboration. The initial deployment targets one private workspace, while new workspace records remain scoped in the database.

## Stage status in the combined Phase 6 package

| Stage | Scope | Delivery |
|---|---|---|
| 1 | Workspace schema and security primitives | Combined Stages 1 + 2 package |
| 2 | Owner bootstrap, accounts, password login, MFA, invitations and sessions | Combined Stages 1 + 2 package |
| 3 | Server-side roles, repository permissions and API enforcement | Combined Stages 3 + 4 package |
| 4 | Team chat, message history, WebSocket delivery and Redis presence | Combined Stages 3 + 4 package |
| 5 | Workspace sign-in UI, member/admin screens, chat and presence UI | Combined Stages 5 + 6 package |
| 6 | Integration, readiness, security hardening, backup and deployment guide | Combined Stages 5 + 6 package |

The stages were delivered in combined code packages to save installation time. A combined package does not replace stage-specific acceptance testing.

## Roles

- `owner`: sole workspace owner; full control and ownership-sensitive actions.
- `workspace_admin`: manage normal members, invitations, workspace access, presence and audit records.
- `reviewer`: work with repositories granted by the workspace administrator and participate in chat.
- `viewer`: read authorized content; chat UI is read-only and the API rejects writes.

The server authorizes every protected operation. Hiding a navigation link is not a security boundary.

## Authentication and session security

- Individual username/email + password accounts.
- Mandatory authenticator-app TOTP enrollment and verification.
- Single-use recovery codes; session revocation and password change controls.
- HttpOnly session cookie and CSRF double-submit cookie/header.
- Secure cookies when `ENVIRONMENT=production`.
- One-time owner bootstrap token, which must be removed after owner setup.

## Collaboration

- Shared channels, private channels, one-to-one direct messages and small group DMs.
- PostgreSQL stores durable chat history; Redis distributes live messages and tracks WebSocket presence.
- Admins see online/offline and last-seen information. Presence reflects active authenticated connections, not employee activity.
- Private channel and DM messages are accessible only to their participants; administrators do not receive a message-reading bypass.

## Deployment

Follow `PHASE_6_STAGES_1_2_GUIDE.md`, `PHASE_6_STAGES_3_4_GUIDE.md` and `PHASE_6_STAGES_5_6_GUIDE.md` in order. Do not run `docker compose down -v` during normal updates. Keep Postgres and Redis private. Production requires HTTPS and `DASHBOARD_URL` matching the public browser origin exactly.

The Stage 5/6 verification report lists environment checks that cannot be certified until run against the user's actual Docker/PostgreSQL/Redis/browser environment.
