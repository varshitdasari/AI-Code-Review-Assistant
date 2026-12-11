# Phase 6 — Combined Stages 3 and 4 Guide

This is an **overlay** for the Phase 6 Stage 1+2 code already installed. It is not a replacement for the project. Back up the project and database first.

## Scope

### Stage 3 — Roles, permissions and repository access
- Enforces workspace-session authentication on dashboard API routes instead of relying on the Phase 5 GitHub OAuth cookie.
- Roles: owner, workspace_admin, reviewer, viewer.
- Only owner/admin can grant repository access and change member roles (with owner-only protection for administrator appointments).
- Reviewers/viewers see only repositories explicitly assigned in `workspace_repository_permissions`; owner/admin can administer all repositories in the single private workspace.
- Read/write/admin repository access levels are stored per user and repository.
- Mutating endpoints require the existing CSRF cookie/header pair and audit important changes.

### Stage 4 — Team chat and presence backend
- Public channels are seeded on first channel-list request: #general, #engineering, #reviews, #announcements.
- Private channels and one-to-one direct conversations.
- Durable message history in PostgreSQL; live fan-out through Redis Pub/Sub.
- WebSocket endpoints validate workspace session and browser Origin; channel sockets also validate channel membership. `/ws/workspace/presence` keeps app-wide presence alive even when a user is not viewing a chat channel. The Nginx `/ws/` proxy forwards WebSocket upgrade headers.
- Redis presence heartbeats expire automatically; admin presence endpoint reports online/offline and last session activity.
- Viewer role is read-only; reviewer/admin/owner can post and create channels.

## Installation (Windows PowerShell)

1. Stop the development stack: `docker compose down` (do not use `-v`).
2. Make a full copy of `C:\Projectsi-code-review-assistant` and a database backup.
3. Extract this ZIP into a temporary directory.
4. Copy the ZIP's `ai-code-review-assistant` folder contents into the existing project, preserving paths. Allow the listed files to merge/replace. Do not delete the existing project.
5. Ensure `WORKSPACE_AUTH_SECRET`, `WORKSPACE_ENCRYPTION_KEY`, `WORKSPACE_BOOTSTRAP_TOKEN`, `DATABASE_URL`, `REDIS_URL`, and `DASHBOARD_URL` are set in `.env`. Keep secrets out of source control. `REDIS_URL` should point to the Redis service.
6. Rebuild the API so the new `redis` Python dependency is installed:
   `docker compose build api`
7. Start PostgreSQL and Redis, then apply migrations:
   `docker compose up -d postgres redis`
   `docker compose run --rm api alembic upgrade head`
8. Start the application:
   `docker compose up -d --build`
9. Check API logs:
   `docker compose logs --tail=150 api`
10. Confirm `/docs` includes `workspace access control` and `workspace team chat` routes. WebSocket route is `/ws/workspace/chat/{channel_id}`.

## API smoke test sequence

Use the owner workspace login from Stage 2 to establish the `workspace_session` and `workspace_csrf` cookies. Send the `workspace_csrf` cookie value as `X-CSRF-Token` for POST/PATCH/PUT/DELETE requests.

- `GET /api/v1/workspace/access/me`
- `GET /api/v1/dashboard/overview` (workspace session required)
- `GET /api/v1/workspace/chat/channels` (creates default channels on first use)
- `GET /api/v1/workspace/chat/channels/{channel_id}/messages`
- `POST /api/v1/workspace/chat/direct` with `{"user_ids":[2,3]}` for a one-to-one or small-group conversation
- `POST /api/v1/workspace/chat/channels/{channel_id}/messages` with `{"body":"Team discussion test"}`
- `GET /api/v1/workspace/chat/presence` (owner/admin only)

Grant a reviewer/viewer repository access with `PUT /api/v1/workspace/repository-permissions` and JSON `{"user_id":2,"repository_id":1,"access_level":"read"}`. No repo assignment means no repository review data is visible to that member.

## Important boundaries

- This package implements backend APIs and WebSocket infrastructure. The React login/admin/chat screens are Stage 5 and are not included here.
- Phase 5 GitHub OAuth endpoints remain present, but dashboard data APIs now require the Phase 6 workspace session. Stage 5 must add the workspace login UI and route guards before ordinary browser users can use the dashboard again.
- CI trigger authentication remains a separate machine-to-machine bearer-secret flow. Do not reuse a user's browser session or CI secret for chat.
- Redis must be available for live delivery and presence. Message history remains in PostgreSQL if Redis briefly fails; clients can reload history.
- Presence is connection-based and expires after the configured TTL; it is not proof that a person is actively reading the screen.
- The first release is one workspace. Do not treat this as multi-tenant SaaS without a separate tenant-isolation review.

## Verification checklist

- [ ] Back up database and source tree.
- [ ] Alembic upgrade reaches `20261207_04`.
- [ ] Owner can access all repositories.
- [ ] Reviewer/viewer with no repository grants sees no review/repository records.
- [ ] Explicit read grant exposes only that repository.
- [ ] Viewer cannot post messages or create channels.
- [ ] Reviewer can post in channels they can access.
- [ ] Private channel and DM are invisible to non-members (404 response).
- [ ] WebSocket connects with a valid workspace session and correct Origin.
- [ ] Two connected users receive messages in real time.
- [ ] Admin presence endpoint reports online/offline and last-seen values.
- [ ] Existing GitHub webhook and CI Action smoke tests still pass.

## Rollback

If the new stage fails, stop the stack. Restore the project backup and database backup together. Do not downgrade migrations after chat data has been written unless you intentionally accept losing chat tables and messages.
