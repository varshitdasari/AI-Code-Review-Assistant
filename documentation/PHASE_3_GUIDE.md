# Phase 3 — Multi-Pass Review & Critic Engine

This guide applies Phase 3 to the existing project at:

```text
C:\Projects\ai-code-review-assistant
```

It preserves the existing Phase 1 webhook and inline-comment workflow and the Phase 2 AST index, pgvector storage, PostgreSQL full-text search and caller/callee retrieval.

> **Credential safety:** The ZIP that was supplied for inspection contained `.env` and `secrets/github-app-private-key.pem`. The Phase 3 project archive deliberately excludes `.env`, `.git` and private keys. Treat the uploaded credentials as exposed. Rotate the GitHub App private key and webhook secret, and replace any API tokens or other credentials that were in the uploaded `.env`. Do not copy old secrets into this guide, source files or test fixtures.

## 0. What Phase 3 adds

When a pull request is opened, reopened or synchronized:

1. The existing webhook validates GitHub's HMAC signature and checks the delivery ID.
2. The reviewer reads the PR diff and fetches the file contents at the PR head commit.
3. The static pre-filter checks added lines for SQL injection indicators, hardcoded credential literals and request-controlled file paths.
4. The security review pass looks for security defects.
5. The quality review pass looks for correctness, reliability and maintainability defects.
6. Pydantic validates the model output before it can enter the review pipeline.
7. The critic requires a valid file, an added line number and evidence that matches the source. When the OpenAI provider is enabled, a separate model critic also reviews candidates.
8. Accepted findings become GitHub inline comments. A one-line suggestion is included only when a safe replacement line is supplied.

Phase 2 hybrid retrieval is used as optional repository context. If the repository has not been indexed, the review continues without RAG context. A RAG failure does not stop the PR review.

The default provider is `disabled`. In this mode, the deterministic pre-filter and evidence gate still work, but the security LLM, quality LLM and model-based critic do not run. Enable the OpenAI provider only after setting an API key and deciding that the changed source and retrieved code may be sent to that service.

## 1. Backup the working Phase 2 project

Open PowerShell and run:

```powershell
cd C:\Projects
Copy-Item .\ai-code-review-assistant .\ai-code-review-assistant-backup-phase2 -Recurse
```

Check that the backup exists:

```powershell
Test-Path C:\Projects\ai-code-review-assistant-backup-phase2
```

It should return `True`.

Do not run `docker compose down -v`; the `-v` option removes named volumes and can delete your PostgreSQL data.

## 2. Install the Phase 3 files

Download the Phase 3 project ZIP supplied with this guide. Extract it into a temporary folder, then merge its project files into your existing project.

```powershell
$ZipPath = Join-Path $env:USERPROFILE "Downloads\ai-code-review-assistant-phase3.zip"
$TempPath = Join-Path $env:TEMP "ai-code-review-assistant-phase3"
$ProjectPath = "C:\Projects\ai-code-review-assistant"

if (Test-Path $TempPath) {
    Remove-Item $TempPath -Recurse -Force
}
Expand-Archive -LiteralPath $ZipPath -DestinationPath $TempPath -Force
$Phase3Source = Join-Path $TempPath "ai-code-review-assistant"
Copy-Item -Path (Join-Path $Phase3Source "*") -Destination $ProjectPath -Recurse -Force
```

The Phase 3 ZIP does not contain `.env`, `.git` or the `secrets` directory. Your local `.env`, Git history and private-key file are therefore not replaced by this merge. Still, rotate the credentials that were present in the uploaded ZIP before using the app.

After rotating the GitHub App private key, store the replacement locally at the path already mounted by `docker-compose.yml`:

```powershell
cd C:\Projects\ai-code-review-assistant
New-Item -ItemType Directory -Force .\secrets | Out-Null
```

Place the newly generated key file at:

```text
C:\Projects\ai-code-review-assistant\secrets\github-app-private-key.pem
```

Do not add that file to the ZIP or commit it to Git. Update the webhook secret and any API tokens in your local `.env` and in their corresponding provider settings.

Confirm the destination:

```powershell
Get-ChildItem C:\Projects\ai-code-review-assistant\apps\api\app\services
Get-ChildItem C:\Projects\ai-code-review-assistant\apps\api\app\schemas
```

## 3. Exact Phase 3 file changes

### New files

```text
apps/api/app/schemas/__init__.py
apps/api/app/schemas/review.py
apps/api/app/services/static_prefilter.py
apps/api/app/services/review_llm_client.py
apps/api/app/services/critic_service.py
apps/api/app/services/suggestion_service.py
apps/api/tests/test_phase3_review.py
apps/api/tests/fixtures/phase3/sql_injection.py
apps/api/tests/fixtures/phase3/hardcoded_secret.py
apps/api/tests/fixtures/phase3/path_traversal.py
documentation/PHASE_3_GUIDE.md
```

### Updated files

```text
apps/api/app/config.py
apps/api/app/main.py
apps/api/app/services/review_service.py
apps/api/app/integrations/github/client.py
apps/api/requirements.txt
.env.example
README.md
```

### Existing Phase 1/2 files left unchanged

```text
apps/api/app/database/models.py
apps/api/app/database/session.py
apps/api/app/services/embeddings.py
apps/api/app/services/indexing_service.py
apps/api/app/services/retrieval_service.py
apps/api/app/integrations/github/auth.py
packages/diff_parser/parser.py
packages/code_intelligence/parser.py
docker-compose.yml
apps/api/Dockerfile
```

`apps/api/app/integrations/github/client.py` is updated only to retrieve PR file lists with pagination; its existing file-content and inline-comment functions remain compatible.

No new database table or column is required for this Phase 3 implementation. Existing index rows remain in place.

## 4. Understand the important modules

| File | Responsibility |
|---|---|
| `app/schemas/review.py` | Pydantic finding and critic decision models. |
| `app/services/static_prefilter.py` | Conservative deterministic candidate detection and source redaction. |
| `app/services/review_llm_client.py` | OpenAI Responses API calls using JSON Schema structured output. |
| `app/services/critic_service.py` | Verifies finding path, added line number and exact evidence; optionally runs model critic. |
| `app/services/suggestion_service.py` | Formats accepted findings as inline comments and validates one-line suggestions. |
| `app/services/review_service.py` | Connects GitHub PR files, static checks, Phase 2 retrieval, both LLM passes, critic and GitHub comments. |
| `app/config.py` | Phase 3 configuration, with model review disabled by default. |

The existing `review_pull_request(payload) -> int` function remains the entry point called by `main.py`. Its return value is still the count of comments successfully posted. The original Phase 1 `AI_REVIEW_TEST` marker comment is preserved.

## 5. Update your local `.env`

Open this file in VS Code:

```text
C:\Projects\ai-code-review-assistant\.env
```

Keep your existing Phase 1 and Phase 2 settings. Add these Phase 3 variables:

```dotenv
# Phase 3: begin in static-only mode
REVIEW_LLM_PROVIDER=disabled
REVIEW_LLM_BASE_URL=https://api.openai.com/v1
REVIEW_LLM_MODEL=gpt-4.1-mini
REVIEW_LLM_TIMEOUT_SECONDS=60
REVIEW_LLM_MAX_OUTPUT_TOKENS=6000
REVIEW_MIN_CONFIDENCE=0.65
REVIEW_MAX_FILES_PER_PR=20
REVIEW_MAX_FILE_CHARS=9000
REVIEW_MAX_CONTEXT_CHARS=36000
REVIEW_RAG_CONTEXT_LIMIT=5
REVIEW_MAX_COMMENTS_PER_PR=25
```

Do not overwrite your existing `.env` with `.env.example`. `.env.example` is a template; `.env` holds your private local values.

### 5.1 First run without an LLM

Leave:

```dotenv
REVIEW_LLM_PROVIDER=disabled
```

This permits local testing of the static checks and evidence gate without external model calls or model API billing.

### 5.2 Enable both LLM passes and the model critic

Only after you have an API key and have reviewed your source-code data handling, update your local `.env`:

```dotenv
REVIEW_LLM_PROVIDER=openai
OPENAI_API_KEY=YOUR_ROTATED_API_KEY
REVIEW_LLM_MODEL=gpt-4.1-mini
```

Keep the key private. Do not put a real API key into a test fixture, code file, pull request or chat message.

When this setting is enabled, the reviewer makes three model requests per reviewed PR: one security pass, one quality pass and one critic pass. The source context and available RAG snippets are sent to the configured model endpoint. Secret-like values matching the included redaction rules are masked first, but automated redaction is not perfect. Use a test repository and avoid sending confidential code or real secrets unless your organization's data-handling requirements permit it.

The adapter uses the OpenAI **Responses API** and its `text.format` JSON Schema structured-output configuration. HTTPX is already a project dependency, so no separate OpenAI Python SDK is needed. The schema response is then validated again with Pydantic. See the official [Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses) and [Responses API reference](https://developers.openai.com/api/reference/resources/responses/methods/create).

The model name must be available to your API project and support Structured Outputs. If your account does not have access to the configured model, choose an available compatible model in `REVIEW_LLM_MODEL`.

## 6. Build and start the application on Windows

In PowerShell:

```powershell
cd C:\Projects\ai-code-review-assistant
docker compose down
docker compose up -d --build
docker compose ps
```

`docker compose down` without `-v` keeps the named PostgreSQL volume.

Check the API logs:

```powershell
docker compose logs --tail=150 api
```

Check that the API responds:

```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/
```

Expected health response:

```json
{"status":"healthy"}
```

The root endpoint should report phase `3` and completed phases `[1, 2]`.

## 7. Run the automated tests

Run inside the API container so that the same dependencies as the application are used:

```powershell
docker compose exec api python -m pytest -q
```

The uploaded Phase 2 source had six existing tests. Phase 3 adds thirteen focused tests, so the expected total is **19 tests** when all dependencies are installed and all tests pass.

The new Phase 3 tests cover:

- Dynamic SQL construction detection.
- Hardcoded credential detection and redaction.
- Request-controlled file path detection.
- Rejection of findings on lines that were not added.
- Rejection of mismatched evidence.
- Model critic rejection of an otherwise evidence-matched false-positive candidate.
- Safe-join false-positive suppression.
- GitHub suggestion block formatting.
- Structured model response parsing and Pydantic validation.
- GitHub PR file-list pagination.
- All three seeded fixture files are detected by their expected static rules.
- Constant-only SQL interpolation is not automatically reported by the static pre-filter.
- A newly added unsafe path join is reported even when its file-system sink already existed.

You can also run only Phase 3 tests:

```powershell
docker compose exec api python -m pytest -q apps/api/tests/test_phase3_review.py
```

Expected Phase 3-only result: thirteen passed.

## 8. Understand the three seeded PR fixtures

The project includes three intentionally vulnerable, non-production test files:

```text
apps/api/tests/fixtures/phase3/sql_injection.py
apps/api/tests/fixtures/phase3/hardcoded_secret.py
apps/api/tests/fixtures/phase3/path_traversal.py
```

They use a fake demo credential value. They do not contain a real key.

Expected candidate rules:

| Fixture | Expected rule | Evidence location |
|---|---|---|
| `sql_injection.py` | `SQL_INJECTION` | The f-string that builds the SQL query. |
| `hardcoded_secret.py` | `HARDCODED_SECRET` | The literal assigned to `PAYMENT_API_KEY`. |
| `path_traversal.py` | `PATH_TRAVERSAL` | The unsafe path-join line; if only the sink is added, the sink line is used. |

The static detector is intentionally conservative. It tracks simple same-file request-input assignments and is not a full interprocedural taint engine. The model passes can add findings, but the critic still requires the finding's quoted evidence to match an added line in the PR.

## 9. Create a real test pull request

Use a separate test repository where you are allowed to create test branches and PRs. Do not put intentionally vulnerable fixtures into a production repository.

Copy the fixtures into a dedicated folder in that test repository. For example, from the project folder:

```powershell
cd C:\Projects\ai-code-review-assistant
New-Item -ItemType Directory -Force .\phase3-pr-seeds | Out-Null
Copy-Item .\apps\api\tests\fixtures\phase3\*.py .\phase3-pr-seeds\ -Force
```

If the test repository is a separate Git working tree, copy those three files into that repository's working folder instead. Then, inside the test repository:

```powershell
git switch -c test/phase3-security-seeds
git add phase3-pr-seeds
git commit -m "Add Phase 3 review test fixtures"
git push -u origin test/phase3-security-seeds
```

Open a pull request from `test/phase3-security-seeds` to the test repository's default branch.

Your GitHub App must already be installed on that repository and subscribed to Pull request events. Keep the existing webhook configuration. The app needs:

- Metadata: Read-only.
- Contents: Read-only, to fetch source at the PR head commit.
- Pull requests: Read and write, to create review comments.

The supported PR actions in the existing webhook are `opened`, `synchronize` and `reopened`.

### 9.1 Expected result in static-only mode

With `REVIEW_LLM_PROVIDER=disabled`, the deterministic checks should post evidence-backed comments for the three seeded issues. The quality LLM pass and model critic are not active in this mode.

### 9.2 Expected result with the LLM provider enabled

With `REVIEW_LLM_PROVIDER=openai`, the reviewer runs the security and quality passes, validates their structured output, and asks the critic to accept or reject candidates. Findings that do not cite an added line or whose evidence does not match the source are rejected before publication.

You should see the three seeded security issue types represented in review comments. A suggestion block appears only when the model produces a safe single-line replacement. Review each suggested correction before applying it.

## 10. What the static checks do and do not prove

| Check | What it detects | Limitation |
|---|---|---|
| SQL injection | Common dynamically interpolated SQL strings that incorporate request-controlled values, including executions of variables assigned such strings. | Does not prove exploitability or understand every query builder, language or cross-file flow. |
| Hardcoded secret | Credential-named variables assigned non-placeholder string literals and several common token shapes. | Cannot identify every possible secret format. Rotate credentials that were committed. |
| Path traversal | A simple same-file flow from request input into a common file path sink, including a newly added path join consumed by an unchanged sink. | Does not replace a full data-flow analysis; custom sanitizers may need project-specific rules. |
| Evidence critic | Verifies the finding path, added line number and quoted code evidence. | Evidence matching confirms the quote exists; it does not mathematically prove the vulnerability. |

Do not treat a clean review as a security certification. Keep normal tests, human review and security checks in your development process.

## 11. How Phase 2 RAG contributes

The reviewer looks up the repository by its existing `full_name` in the PostgreSQL `repositories` table. If it finds an indexed repository, it calls the existing `hybrid_search()` function and includes a limited number of matching chunks and caller/callee-related snippets in the LLM input.

If no repository has been indexed, the reviewer continues using the changed file's source context. To enable the full RAG path for a test repository:

1. Ensure the GitHub App has Contents: Read-only permission.
2. Ensure the existing repository-indexing flow has indexed that repository.
3. Check the existing repository status endpoint.
4. Open or synchronize the PR after indexing.

The Phase 3 changes do not rebuild or rewrite your Phase 2 index.

## 12. Common errors and fixes

### `Set OPENAI_API_KEY before enabling REVIEW_LLM_PROVIDER=openai`

The `.env` file does not contain `OPENAI_API_KEY`, or the variable is not passed into the API container. Add the key locally, confirm `REVIEW_LLM_PROVIDER=openai`, and rebuild/restart the API container.

### Model request returns HTTP 401

Check that the API key is valid and enabled for API use. Do not paste it into logs or chat. Replace it locally if it was exposed.

### Model request returns HTTP 404 or unsupported model error

The configured model name may not be available to your API project or may not support the requested structured-output format. Set `REVIEW_LLM_MODEL` to a compatible model available to your account.

### Model request returns HTTP 429

The API project may have reached a rate or usage limit. The reviewer logs the error and continues with deterministic findings rather than publishing incomplete model output.

### No review comment appears

Check:

```powershell
docker compose logs --tail=200 api
```

Then verify that the PR webhook reached `/webhooks/github`, the PR action is supported, the diff contains added lines, the changed file can be fetched at the head commit, and Pull requests has write permission. A finding is not posted if its line is not an added line or its evidence does not match the source.

### RAG context unavailable

This is not fatal. Confirm that Phase 2 has indexed the repository and that the selected embedding provider is configured. The review continues without RAG if retrieval fails.

### Existing Phase 1 marker test

The `AI_REVIEW_TEST` marker comment remains in `review_service.py`. Add the marker to a newly added line in a test PR to verify the original inline-comment workflow.

## 13. Phase 3 completion checklist

- [ ] Existing Phase 1 and Phase 2 source files remain present.
- [ ] Existing six tests pass.
- [ ] New eight Phase 3 tests pass.
- [ ] Static pre-filter detects the three seeded security issue types.
- [ ] Hardcoded credential evidence is redacted before external model calls.
- [ ] Security and quality LLM passes return Pydantic-validated output when enabled.
- [ ] Phase 2 retrieval context is included when an index is available.
- [ ] Critic rejects incorrect line numbers and mismatched source evidence.
- [ ] GitHub comments map to added PR lines.
- [ ] Single-line suggestions use GitHub suggestion formatting.
- [ ] The Phase 1 marker inline-comment test still works.
- [ ] PostgreSQL index data and Phase 2 search still work after the rebuild.
- [ ] The three seeded tests have been reviewed in a dedicated test PR.

Once these checks pass, Phase 3 is integrated with the current Phase 1 and Phase 2 application.
