# Phase 4 implementation verification record

This file records checks performed against the Phase 4 working copy before it
was packaged. It distinguishes automated tests from checks that still require
credentials, Docker, or the user's Windows machine.

## Verified in the build environment

| Check | Result | Notes |
|---|---|---|
| Phase 4 automated tests | PASS — 31 passed | `python -m pytest -q apps/api/tests/test_benchmark_*.py` |
| Python compilation | PASS | `python -m compileall -q benchmarks apps/api/tests/test_benchmark_*.py` |
| Runner CLI import/help | PASS | `python -m benchmarks.runner --help` |
| Dataset validation | PASS — 50 cases | 30 dev, 20 holdout; 28 security, 12 quality, 10 clean |
| Full-corpus mocked smoke | PASS | Three mock profiles each processed 50 cases; 150 model/case combinations in the generated comparison workflow. No provider API calls were made. |
| Phase 1–3 implementation files | UNCHANGED | Verified byte-for-byte against the supplied ZIP for `review_service.py`, `critic_service.py`, `static_prefilter.py`, `review_llm_client.py`, review schemas and both parser package entry files. |
| Existing tests excluding unavailable dependencies | PASS — 47 passed, 1 deselected | The deselected pre-existing Phase 3 test imports `review_service.py`, which imports `pgvector`; that package is not installed in this isolated build environment. |

## Environment blockers / not yet verified

1. The full `python -m pytest -q` suite cannot collect in this build
   environment because `tree_sitter_language_pack` is not installed. The
   dependency is already declared in `apps/api/requirements.txt`.
2. One additional pre-existing Phase 3 test cannot run in this environment
   because `pgvector` is not installed. That dependency is also already declared
   in `apps/api/requirements.txt`.
3. Docker is not installed in this build environment, so an image build, Compose
   startup, health check, and in-container test run were not performed here.
4. No live OpenAI, Anthropic, or local-model API calls were performed. The
   shipped `models.example.json` intentionally disables every candidate and
   judge profile. Real model comparison requires the user's model IDs and API
   credentials.
5. The independent judge's human audit requires a person to fill `human_score`
   in the generated `judge_audit.csv`; no human agreement result is claimed.
6. Final holdout performance, all four live ablation rows, real token/cost data,
   and actual candidate/judge reliability remain to be measured after the user
   configures providers and freezes prompts/models.

## Next checks on the Windows project

From `C:\Projects\ai-code-review-assistant`, follow
[`PHASE_4_GUIDE.md`](PHASE_4_GUIDE.md) in order. In particular:

```powershell
docker compose up -d --build api
docker compose exec api python -m pytest -q apps/api/tests/test_benchmark_*.py
docker compose exec api python -m pytest -q
```

Do not remove PostgreSQL volumes while rebuilding. Use `docker compose up -d
--build api`; do not run `docker compose down -v` for this upgrade.
