# Phase 5 Stages 3 + 4 — Verification Record

## Automated checks performed in the build environment

| Check | Result | Notes |
|---|---:|---|
| Python compile check | PASS | `python -m compileall -q apps/api/app apps/api/alembic apps/api/tests` |
| Targeted Stage 3/4 backend tests | PASS — 28 tests | Run with the local SQLite/pgvector compatibility stub because this build environment did not have `pgvector` installed. Project tests use SQLite fixtures. |
| Broader backend tests, excluding code-intelligence module | PASS — 80 tests | `apps/api/tests/test_code_intelligence.py` could not be collected because `tree_sitter_language_pack` was not installed in this environment. |
| TypeScript/TSX syntax transpilation | PASS — 20 files | Syntax-only transpilation with TypeScript 5.8.3; does not replace strict project type-checking. |
| Full `tsc --noEmit` | BLOCKED | `node_modules` is absent; React, React Router, TanStack Query, Recharts and Vitest types could not be resolved. |
| Vitest frontend suite | NOT RUN | npm dependencies unavailable offline; do this on the Windows development machine. |
| Vite production build | NOT RUN | Same missing dependency reason. |
| Docker Compose validation/build | NOT RUN | Docker CLI is not installed in the build environment. |
| PostgreSQL Alembic apply | NOT RUN | No PostgreSQL service available in this build environment. The running app's `create_all()` path is covered indirectly by model-level tests but no real PostgreSQL migration was executed. |

### Backend test result detail

The final targeted command was:

```text
DATABASE_URL=sqlite:////tmp/phase5_stage34_tests.db
PYTHONPATH=/mnt/data/phase5_stubs:apps/api:packages
python -m pytest -q apps/api/tests/test_review_persistence.py apps/api/tests/test_review_persistence_hook.py apps/api/tests/test_dashboard_persistence_api.py apps/api/tests/test_dashboard_api.py
```

Result: **28 passed**.

The broader test command, with the one dependency-blocked module excluded, returned **80 passed**. The full suite without exclusion stopped at collection with `ModuleNotFoundError: tree_sitter_language_pack`; this is an environment dependency limitation, not a failing assertion.

## Acceptance checklist for the local machine

- [ ] `docker compose config` succeeds.
- [ ] `docker compose up -d --build api dashboard` succeeds without removing volumes.
- [ ] API starts successfully and creates `pr_reviews` and `review_findings` if missing.
- [ ] `python -m pytest -q` passes with the complete project environment installed.
- [ ] `npm run test` passes in `apps/dashboard`.
- [ ] `npm run build` passes in `apps/dashboard`.
- [ ] New webhook-driven PR review is visible in Reviews.
- [ ] Review detail matches accepted findings and GitHub comment links.
- [ ] Hotspot ranking follows severity weights and latest-finding tie-breaker.
- [ ] Repository metrics display expected index counts.
- [ ] Overview KPIs, severity/category charts and 14-day activity use persisted records.
- [ ] Existing Phase 1–4 behavior and benchmark files remain unchanged.

Do not mark the browser/Docker/PostgreSQL checks complete until they have actually been run on the target machine.
