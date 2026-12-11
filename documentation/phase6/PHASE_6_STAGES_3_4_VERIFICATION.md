# Phase 6 Stages 3+4 Verification

## Checks completed in this build environment
- Python `compileall` completed successfully for the API application and the new test module.
- AST parsing completed successfully for all API Python files.
- Alembic revision ancestry is continuous: `20261207_01` → `20261207_02` → `20261207_03` → `20261207_04`.
- 21 focused Stage 1–4 security/contract tests passed.
- The focused test run used lightweight local import stubs for `pgvector`, Redis and Tree-sitter because those packages are not installed in this build environment. It did not exercise a real Redis server or PostgreSQL database.

## Not verified here
- Real PostgreSQL Alembic upgrade and migration rollback.
- Redis Pub/Sub delivery across multiple API workers and expiring presence under reconnects.
- Browser WebSocket cookie/Origin behavior through the actual Nginx container.
- Full Phase 1–5 regression suite and live GitHub webhook/CI execution.
- Frontend login, member-management, chat and presence screens; these are Stage 5.

## Run on the actual project
From `apps/api`, after rebuilding the API image and installing `requirements.txt`:

```powershell
pytest -q tests/test_phase6_access_chat_contract.py tests/test_phase6_workspace_security.py tests/test_phase6_workspace_auth_security.py tests/test_phase6_workspace_auth_contract.py
```

Then apply `alembic upgrade head` against the real PostgreSQL service and complete every item in `PHASE_6_STAGES_3_4_GUIDE.md`. A test passing with import stubs is not evidence that production Redis or PostgreSQL behavior has been verified.
