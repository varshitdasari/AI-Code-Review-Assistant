# AI-Powered Code Review Assistant

A GitHub App project built in phases. Phase 1 supplies webhook verification, unified-diff parsing and a deterministic inline-comment smoke test. Phase 2 adds Tree-sitter AST chunking, code symbol/import/reference indexing, pgvector plus PostgreSQL full-text hybrid search, and incremental indexing on GitHub push events. Phase 3 adds a static security pre-filter, separate security and quality LLM passes, Pydantic validation, a false-positive critic and GitHub suggestion comments.

## Quick start

1. Create your local `.env` from `.env.example`, preserving your real GitHub App settings and adding the Phase 2 settings shown in `documentation/PHASE_2_GUIDE.md`.
2. Keep your GitHub App private key in `secrets/github-app-private-key.pem`; never commit or upload it.
3. From the project root, run `docker compose up -d --build`.
4. Read `documentation/PHASE_2_GUIDE.md` for repository indexing and hybrid search. Read `documentation/PHASE_3_GUIDE.md` for multi-pass PR review configuration, Windows setup and seeded vulnerability acceptance tests.

## Main components

- `packages/diff_parser`: Phase 1 unified diff mapping.
- `packages/code_intelligence`: Tree-sitter parsing, AST chunks, imports and call references.
- `apps/api/app/services/indexing_service.py`: initial and incremental repository indexing.
- `apps/api/app/services/embeddings.py`: configurable embedding provider.
- `apps/api/app/services/retrieval_service.py`: pgvector + `tsvector` hybrid retrieval with reciprocal rank fusion.
- `apps/api/app/services/static_prefilter.py`: deterministic candidate checks for SQL injection, hardcoded secrets and path traversal.
- `apps/api/app/services/review_llm_client.py`: opt-in OpenAI Responses API structured-output adapter.
- `apps/api/app/services/critic_service.py`: added-line evidence gate and optional critic pass.
- `apps/api/app/services/suggestion_service.py`: evidence-backed GitHub suggestions.
- `apps/api/app/schemas/review.py`: Pydantic review and critic schemas.
- `apps/api/app/database/models.py`: repository, file, chunk, symbol, import, reference and audit tables.

## Important

The default `hashing` embedding provider is a deterministic development fallback, not a neural semantic model. Configure the optional OpenAI embedding provider for stronger semantic retrieval and re-index after switching providers. Phase 2 currently uses SQLAlchemy `create_all` for a simple local setup; add Alembic migrations and durable background indexing jobs before production deployment.

## Phase 4: Benchmark & Evaluation

Phase 4 adds a 50-case benchmark (30 development / 20 holdout), multi-provider
model comparison (OpenAI-compatible, Anthropic Claude and local/open-source
endpoints), strict ground-truth Precision/Recall/F1 with file/line localization,
an independent explanation-quality judge, critic/RAG ablations, and reproducible
reports. Start with `documentation/PHASE_4_GUIDE.md`; copy
`benchmarks/configs/models.example.json` to the ignored local
`benchmarks/configs/models.json` and keep credentials in `.env` only.

Example development run from PowerShell:

```powershell
docker compose exec api python -m benchmarks.runner --split dev
```
