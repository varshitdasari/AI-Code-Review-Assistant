# Phase 5 — ReviewOps dashboard, authentication and CI integration

## Scope

Phase 5 consists of seven stages. The combined source package contains the implementation for Stages 1–7; local build, deployment and real-GitHub acceptance still must be verified in the target environment.

| Stage | Included capability |
|---|---|
| 1 | React Router pages, lazy loading, TanStack Query, loading/error/empty states and frontend tests |
| 2 | Evaluation validity flags, separate dev/holdout trends, filters, pagination and safe run-detail API |
| 3 | PR review/finding database models, additive Alembic migration, redacted/idempotent persistence, overview/hotspot/repository APIs |
| 4 | Dashboard pages connected to real review, finding, hotspot and repository data |
| 5 | GitHub OAuth, signed HttpOnly cookie sessions, user/org allowlist, protected dashboard API and security headers |
| 6 | Bearer-protected CI trigger/status API, SHA/App/PR preflight, reusable composite GitHub Action and example workflow |
| 7 | Docker health/dependency hardening, Alembic files in API image, unprivileged dashboard runtime, reproducible npm lockfile workflow, deployment/verification docs and clean release packaging/scanning |

## Safety boundaries retained

- Phase 1 webhook HMAC verification and `AuditEvent` duplicate-delivery protection remain unchanged.
- Phase 1–4 review, prompt, critic, evidence-validation and benchmark scoring behavior is not modified by the Phase 5 delivery.
- The only Phase 1–3 service hook is the separately guarded, best-effort finding persistence call described in the Stage 3 guide. Persistence errors must not block GitHub comments or change accepted findings.
- Browser code does not receive `.env` values, OAuth client secrets, session signing keys, CI trigger secrets, GitHub App keys or benchmark model credentials.
- Existing PostgreSQL data and named volumes must be preserved. Never run `docker compose down -v` during upgrade.

## Install order

1. Back up the working project and keep the backup outside the repository.
2. Merge Stages 1–2, then Stages 3–4, then Stages 5–6, then the Stage 7 overlay. Use each stage's overlay rather than blindly replacing a working tree with a full-source ZIP.
3. Preserve the existing `.env` and `secrets/github-app-private-key.pem`; add only missing variables from `.env.example`.
4. Generate and commit `apps/dashboard/package-lock.json` by running `scripts/prepare_dashboard_lock.ps1` on a machine with npm registry access. The source package did not include a lockfile, so the build deliberately requires one rather than silently resolving unpinned dependencies.
5. Follow `README_DEPLOYMENT.md` to build, start and apply the additive migration.
6. Run every item in `documentation/PHASE_5_VERIFICATION.md` and the Stage 7 verification guide. A package is not considered fully accepted until the real same-repository PR CI test passes.

## Stage guides

- `PHASE_5_STAGES_1_2_GUIDE.md` — frontend foundations and evaluation reporting.
- `PHASE_5_STAGES_3_4_GUIDE.md` — review persistence, findings and real dashboard data.
- `PHASE_5_STAGES_5_6_GUIDE.md` — GitHub OAuth and CI Action.
- `PHASE_5_STAGES_7_GUIDE.md` — Docker/deployment hardening and clean packaging.
- `README_DEPLOYMENT.md` — local deployment, configuration, operations and production considerations.

## Local service endpoints

- Dashboard: `http://localhost:3000`
- API health: `http://localhost:8000/health`
- API docs (development only): `http://localhost:8000/docs`

The dashboard container listens on port 8080 internally and is mapped to host port 3000. Nginx proxies `/api/*` to the API service. The CI Action must use an API URL reachable by the GitHub-hosted runner; `localhost` on that runner is not the developer's computer.

## Evaluation validity behavior

Phase 4 benchmark scoring remains independent of the dashboard. Model results with a missing `case_failure_rate` or one above 10% are flagged invalid; the dashboard excludes invalid results from trend charts by default while allowing inspection through the invalid-run toggle. Development and holdout splits are never combined into one trend.

## Known deployment limitations

Docker Compose is a local/single-host baseline. Production deployment still requires a TLS reverse proxy/load balancer, controlled network exposure for PostgreSQL and Redis, reliable secret injection, database backups and restore tests, monitoring, OAuth/GitHub App review, and a public HTTPS API URL for GitHub Actions. Phase 5 local tests do not by themselves establish production readiness.
