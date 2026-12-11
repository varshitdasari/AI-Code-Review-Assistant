# AI-Powered Code Review Assistant

A GitHub App project that reviews pull requests, indexes repository code intelligence, evaluates review quality, and exposes the results through the ReviewOps dashboard.

## Capabilities

- **Phase 1:** GitHub webhook signature verification, delivery de-duplication, unified-diff parsing and inline PR comments.
- **Phase 2:** Tree-sitter AST chunking, symbol/import/reference extraction, pgvector + PostgreSQL full-text hybrid search, and incremental indexing.
- **Phase 3:** Static security prefilter, separate security/quality LLM review passes, Pydantic validation, critic/evidence gates and GitHub suggestion comments.
- **Phase 4:** 50-case benchmark dataset, model comparison, holdout metrics, localization scoring, explanation-quality judge and critic/RAG ablations.
- **Phase 5:** ReviewOps dashboard, evaluation reporting, persisted PR reviews/findings, GitHub OAuth session authentication, protected CI trigger endpoint, reusable GitHub Action, Docker hardening and release packaging checks.

## Quick start (local Compose)

1. Create `.env` from `.env.example`. Preserve real GitHub App settings and keep credentials out of source control.
2. Keep the GitHub App private key in `secrets/github-app-private-key.pem` (or configure the matching mounted path).
3. Generate the dashboard lockfile and verify frontend tests/build once on a machine with npm registry access:

   ```powershell
   .\scripts\prepare_dashboard_lock.ps1
   ```

   Commit `apps/dashboard/package-lock.json`; the dashboard image uses `npm ci` and requires the lockfile.
4. Configure the GitHub OAuth App, dashboard allowlist, session secret and separate CI trigger secret as described in `README_DEPLOYMENT.md`.
5. From the repository root, run:

   ```powershell
   docker compose config
   docker compose up -d --build
   docker compose exec api python -m alembic -c alembic.ini upgrade head
   docker compose ps
   ```
6. Open `http://localhost:3000`. The API health endpoint is `http://localhost:8000/health`.

Do not run `docker compose down -v` during upgrades; that deletes the named PostgreSQL data volume.

## Main components

- `packages/diff_parser`: Phase 1 unified-diff mapping.
- `packages/code_intelligence`: Tree-sitter parsing, AST chunks, imports and call references.
- `apps/api/app/services/indexing_service.py`: initial and incremental repository indexing.
- `apps/api/app/services/retrieval_service.py`: pgvector + PostgreSQL full-text hybrid retrieval.
- `apps/api/app/services/review_service.py`: existing PR review pipeline with the single guarded best-effort persistence hook.
- `apps/api/app/services/review_persistence.py`: redaction and idempotent PR review/finding persistence.
- `apps/api/app/api/v1/auth.py`: GitHub OAuth and signed dashboard sessions.
- `apps/api/app/api/v1/ci.py`: separate-secret-protected CI trigger/status API.
- `apps/dashboard`: React + TypeScript ReviewOps dashboard.
- `.github/actions/ai-code-review`: reusable composite Action for same-repository PR reviews.

## Development and evaluation

The default `hashing` embedding provider is a deterministic development fallback, not a neural semantic model. Configure the optional OpenAI embedding provider for stronger semantic retrieval and re-index after switching providers.

Phase 4 benchmark reports are read by the dashboard; dashboard validity flags do not alter benchmark scoring. Results with a missing case-failure rate or a rate above 10% are marked invalid and excluded from trend charts by default. Keep local benchmark model credentials in `.env`; `benchmarks/configs/models.json` is a local ignored file and must not be included in release archives.

Example development benchmark run:

```powershell
docker compose exec api python -m benchmarks.runner --split dev
```

## Documentation

- `README_DEPLOYMENT.md` — configuration, Docker Compose deployment, migration, CI setup, release packaging and operational considerations.
- `documentation/PHASE_2_GUIDE.md` — AST indexing and hybrid retrieval.
- `documentation/PHASE_3_GUIDE.md` — multi-pass review behavior and verification.
- `documentation/PHASE_4_GUIDE.md` — benchmark/evaluation workflow.
- `documentation/PHASE_5_GUIDE.md` — overall Phase 5 architecture and stage map.
- `documentation/PHASE_5_VERIFICATION.md` — final acceptance checklist.
- `PHASE_5_STAGES_1_2_GUIDE.md` through `PHASE_5_STAGES_7_GUIDE.md` — detailed stage installation guides.

Phase 5 Compose is a local/single-host baseline. Public deployment needs HTTPS termination, secure secret injection, restricted database/cache network access, backups, monitoring and a separate production security review.
