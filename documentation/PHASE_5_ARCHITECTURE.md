# Phase 5 — ReviewOps dashboard architecture

Phase 5 adds a session-authenticated dashboard, persisted review analytics, evaluation reporting and an optional GitHub Actions trigger around the existing Phase 1–4 review and benchmark capabilities.

## Runtime components

```text
GitHub pull_request / push webhook
          |
          v
POST /webhooks/github
  - verify HMAC signature
  - preserve AuditEvent delivery de-duplication
          |
          v
Existing indexing / PR review services
          |
          +----> GitHub PR review comments
          |
          +----> best-effort PRReview + ReviewFinding persistence
                         |
                         v
               PostgreSQL / pgvector
                         |
                         v
Browser -> Nginx (unprivileged, :8080)
              |                 |
              | /               | /api/* proxy
              v                 v
       React ReviewOps       FastAPI
       React Router             |
       TanStack Query           +-- GitHub OAuth + signed HttpOnly session
                                +-- authenticated dashboard API
                                +-- evaluation report reader
                                +-- Bearer-protected CI API

GitHub Actions composite action
          |
          v
POST /api/v1/ci/review (CI_TRIGGER_SECRET)
          |
          v
GitHub App PR/SHA/install preflight
          |
          v
Existing PR review pipeline (not a second review engine)
```

## Authentication boundaries

- Dashboard sign-in uses GitHub OAuth authorization-code flow with a CSRF state value.
- The API creates a signed, HttpOnly, SameSite=Lax session cookie. Production cookies are Secure when `ENVIRONMENT=production`.
- `DASHBOARD_ALLOWED_GITHUB_USERS` and `DASHBOARD_ALLOWED_GITHUB_ORGS` provide the allowlist. If both are empty, login is denied.
- `/api/v1/dashboard/*` requires a valid session. The legacy `X-API-Key` fallback is restricted to development and is not a production authentication mechanism.
- The CI trigger uses a separate `CI_TRIGGER_SECRET` Bearer credential. It is never sent to the browser and must differ from the OAuth/session, webhook and API access secrets.
- GitHub webhook signature verification and delivery de-duplication remain in the original webhook path.

## Review persistence

`PRReview` stores pull-request review metadata. `ReviewFinding` stores accepted, redacted finding metadata and publication links. The single guarded persistence hook is best-effort: persistence failure is logged but does not suppress or rewrite findings and does not interrupt GitHub comment publication. Existing `AuditEvent` rows are not backfilled into review history.

The initial Alembic migration creates only `pr_reviews` and `review_findings` and their indexes. It does not drop or recreate Phase 1/2 tables. The API still calls `Base.metadata.create_all()` during the local startup path; running the additive migration records a versioned schema state and is safe with the migration's `IF NOT EXISTS` statements.

## Evaluation reporting

The dashboard reads saved Phase 4 reports. It does not modify benchmark scoring or rewrite report files. A model result is considered valid only when `case_failure_rate` is present and is at most 10%; invalid results remain inspectable but are excluded from trend charts by default. Development and holdout trends remain separate.

## CI request path

The CI endpoint validates the repository, pull number and 40-character head SHA, then verifies that the GitHub App is installed and the pull request is open at the submitted SHA. Fork PRs are rejected unless explicitly enabled. An existing review for the same repository, PR and SHA is reused. The background task calls the same `review_pull_request` service used by the webhook flow.

GitHub-hosted Actions runners cannot reach a developer machine's `localhost`. Set the Action's API URL to an HTTPS API host reachable by the runner. The example workflow intentionally skips fork PRs and does not use `pull_request_target` to expose secrets to untrusted code.

## Deployment topology

Docker Compose keeps the existing `api`, `dashboard`, `postgres` and `redis` services and the existing `postgres_data` and `tree_sitter_cache` named volumes. The API has an HTTP health check; the dashboard waits for API health before starting. The dashboard build uses Node.js 26 LTS, `npm ci` and a committed lockfile. Its Nginx runtime uses an unprivileged image and listens on container port 8080 (host port 3000 by default).

Compose is a local/single-host deployment baseline, not a complete production platform. Production use requires HTTPS termination, secure secret injection, access controls/firewall rules for database and Redis, database backups, monitoring, and a reviewed GitHub App/OAuth configuration.
