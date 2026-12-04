# Phase 2 — AST Chunking & Hybrid Code RAG

This guide adds Phase 2 to the existing Phase 1 GitHub App. It preserves the Phase 1 webhook verification and deterministic inline-comment smoke test.

## 0. What Phase 2 does

1. GitHub sends a `push` webhook to the same FastAPI webhook endpoint.
2. The backend asks GitHub for changed paths (or the full file tree for the first index).
3. Tree-sitter parses supported source files into syntax trees.
4. The parser creates chunks around functions, classes, methods and other declarations, and extracts imports and call references.
5. The indexer stores files, chunks, symbols, imports and references in PostgreSQL.
6. Each code chunk receives a 1,536-dimensional embedding. The database stores it in `pgvector`.
7. PostgreSQL `tsvector` supplies the keyword-search branch.
8. The search endpoint combines vector and keyword result rankings with Reciprocal Rank Fusion (RRF), then adds unambiguous caller/callee relationships.

## 1. Important security step before using the ZIP

The ZIP supplied for inspection contained a real `.env` and `secrets/github-app-private-key.pem`. Neither file is included in the Phase 2 ZIP. Because credentials were present in an uploaded archive, rotate the GitHub App private key and webhook secret before continuing:

1. Open your GitHub App settings and generate a new private key.
2. Replace `secrets/github-app-private-key.pem` on your computer with the new key.
3. Remove/revoke the old private key in the GitHub App settings after confirming the new one works.
4. Generate a new webhook secret, update it in GitHub App settings, and update `GITHUB_WEBHOOK_SECRET` in your local `.env`.
5. Never upload `.env`, private keys, access tokens or the `secrets` folder again. `.gitignore` now excludes them.

Do not paste secrets into chat or commit them to Git.

## 2. Put the Phase 2 files into your existing project

The project root remains:

```powershell
C:\Projects\ai-code-review-assistant
```

Make a backup of your working Phase 1 folder first. Extract the Phase 2 ZIP to a temporary folder. Copy the extracted `ai-code-review-assistant` contents over your existing project folder, allowing files to merge/replace when Windows asks.

The ZIP contains no `.env`, `.git` directory or private key, so your local credentials and Git history are not replaced. It includes the Phase 1 source files plus Phase 2 additions. Do not delete your local `.env` or private-key file.

New or updated important files:

```text
apps/api/app/
├── config.py                         # Phase 2 settings
├── main.py                           # retains webhook; adds push, index and search routes
├── database/
│   ├── models.py                     # repository/file/chunk/symbol/import/reference tables
│   └── session.py                    # pgvector extension + create_all
├── integrations/github/client.py     # GitHub tree/compare/content API helpers
└── services/
    ├── embeddings.py                 # hashing/OpenAI embedding providers
    ├── indexing_service.py           # initial and incremental index operations
    ├── retrieval_service.py          # hybrid retrieval and caller/callee expansion
    └── review_service.py             # existing Phase 1 smoke-test reviewer

packages/code_intelligence/
├── __init__.py
└── parser.py                         # Tree-sitter AST chunking and extraction

apps/api/tests/test_code_intelligence.py
apps/api/requirements.txt
apps/api/Dockerfile
docker-compose.yml
.env.example
pytest.ini
```

## 3. Update your local `.env` safely

Open your existing `.env` in VS Code. Keep the Phase 1 values you already use. Do not replace your existing GitHub App ID or password with the blank template values. Add the following Phase 2 settings at the bottom:

```dotenv
API_ACCESS_TOKEN=PASTE_A_LONG_RANDOM_TOKEN_HERE
EMBEDDING_PROVIDER=hashing
EMBEDDING_DIMENSIONS=1536
OPENAI_API_KEY=
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
INDEX_MAX_FILE_BYTES=500000
INDEX_MAX_REPO_FILES=10000
AST_CHUNK_MAX_CHARS=12000
```

Generate a token locally in PowerShell (this prints a random value; put that value into `.env`):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Keep `API_ACCESS_TOKEN` private. The index and search API endpoints require it in the `X-API-Key` header. The default `EMBEDDING_PROVIDER=hashing` runs without a paid model key. It creates deterministic token-hash vectors for development and testing; it is **not a neural semantic embedding model**. For stronger semantic retrieval, see section 9.

## 4. GitHub App settings

The Phase 1 Pull request event remains enabled. Add the **Push** event to the GitHub App's webhook event subscriptions. Keep repository permissions at least:

- Metadata: Read-only
- Contents: Read-only
- Pull requests: Read and write (required by the existing Phase 1 inline-comment test)

After changing GitHub App permissions/events, save the settings and confirm the app is still installed on your test repository. The same `/webhooks/github` URL and webhook secret are used.

## 5. Build and start the services

Open PowerShell or VS Code's integrated terminal and run these commands from the project root:

```powershell
cd C:\Projects\ai-code-review-assistant
docker compose down
docker compose up -d --build
docker compose ps
```

`docker compose down` does **not** delete the named PostgreSQL data volume. Do not use `docker compose down -v`, because `-v` removes the database volume.

Check startup logs:

```powershell
docker compose logs --tail=100 api
```

Check health:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Expected health response:

```json
{"status":"healthy"}
```

The app creates the `vector` extension and new Phase 2 tables at startup. It does not drop Phase 1 tables. This starter keeps schema setup simple with SQLAlchemy `create_all`; before a production deployment, move schema evolution to versioned Alembic migrations.

### Tree-sitter grammar downloads

The Python package is installed in the API image. Language grammars that are not bundled may be downloaded the first time the parser uses them. The Compose file mounts a named `tree_sitter_cache` volume at `/root/.cache`, so downloaded grammar libraries persist across ordinary container rebuilds. The first parse therefore needs outbound internet access.

## 6. Index a repository for the first time

A push event updates only changed files. For an existing repository, perform one initial full index with the secured API endpoint.

You need the GitHub **installation ID** for the app's installation on that repository. You can obtain it from the installation page URL or from a GitHub webhook payload's `installation.id` field. It is not the GitHub App ID.

In PowerShell, set the same token stored in your `.env` and set your real repository/install values:

```powershell
$apiKey = "PASTE_THE_API_ACCESS_TOKEN_FROM_ENV"
$body = @{
    repository_full_name = "OWNER/REPOSITORY"
    installation_id = 12345678
} | ConvertTo-Json

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/index/repository" `
  -Headers @{ "X-API-Key" = $apiKey } `
  -ContentType "application/json" `
  -Body $body
```

Replace `OWNER/REPOSITORY` and `12345678` with your values. Do not include angle brackets or quote placeholders as real values.

The response reports counts for indexed files, chunks, symbols, imports and call references. Unsupported file types are skipped. Files larger than `INDEX_MAX_FILE_BYTES` are skipped so a very large or generated file cannot consume unlimited resources. A truncated GitHub tree is rejected rather than silently claiming a complete index.

## 7. Check indexing status

```powershell
Invoke-RestMethod `
  -Method Get `
  -Uri "http://127.0.0.1:8000/api/v1/repositories/OWNER/REPOSITORY/status" `
  -Headers @{ "X-API-Key" = $apiKey }
```

The response includes counts for files, chunks, symbols, imports and references, plus the last indexed commit SHA.

## 8. Search indexed code

```powershell
$body = @{
    repository_full_name = "OWNER/REPOSITORY"
    query = "Where is get_customer defined and which functions call it?"
    limit = 8
    include_related = $true
} | ConvertTo-Json

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/search" `
  -Headers @{ "X-API-Key" = $apiKey } `
  -ContentType "application/json" `
  -Body $body
```

The response has:

- `results`: directly retrieved chunks ranked by hybrid search.
- `matched_by`: whether a result came from vector search, keyword search, or both.
- `related`: caller/callee chunks found from references that resolved to exactly one symbol definition.
- `start_line` and `end_line`: source location of each chunk.

The ranking uses Reciprocal Rank Fusion: it combines the ordering of vector results and full-text results instead of adding two scores that have different scales. Ambiguous calls (for example, two different files both defining `load`) are intentionally left unresolved.

## 9. Switch to neural embeddings (optional)

For stronger natural-language semantic matching, configure an OpenAI embedding key in your local `.env`:

```dotenv
EMBEDDING_PROVIDER=openai
EMBEDDING_DIMENSIONS=1536
OPENAI_API_KEY=YOUR_OPENAI_API_KEY
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
```

Then rebuild/restart:

```powershell
docker compose up -d --build
```

**Important:** embeddings created with the hashing provider and OpenAI provider are not compatible in meaning. After changing provider, re-index the repository so all stored chunk vectors use the selected provider. The schema is fixed at `VECTOR(1536)` in this Phase 2 version.

## 10. Verify incremental indexing on push

1. Keep the Cloudflare tunnel running in its own PowerShell window, forwarding to `http://127.0.0.1:8000`.
2. Confirm the GitHub App has the Push event subscribed and its webhook URL is the current tunnel URL plus `/webhooks/github`.
3. Watch API logs in another terminal:

```powershell
docker compose logs -f --tail=50 api
```

4. Change and commit a supported source file in the installed repository, then push it.
5. In GitHub App → Advanced → Recent deliveries, inspect the `push` delivery.
6. Check the repository status endpoint again. The last indexed commit SHA and index counts should reflect the push.
7. Search for the changed function and verify the returned chunk contains the new code, not the previous version.

The push handler uses GitHub's compare endpoint to determine changed files and fetches content at the new commit. It deletes indexed entries for removed files and replaces indexed entries for modified/renamed files. It does not currently implement a background job queue; indexing runs in the webhook request's worker thread. For large repositories, production hardening should move this work to a durable queue with retries and pagination.

## 11. Cross-file caller/callee acceptance test

Create or use two Python files in a test repository.

`app/data_access.py`:

```python
def get_customer(customer_id: int) -> dict:
    return {"id": customer_id, "name": "Example"}
```

`app/customer_service.py`:

```python
from app.data_access import get_customer


def get_customer_profile(customer_id: int) -> dict:
    return get_customer(customer_id)
```

Commit and push both files. Wait for the push webhook to finish. Search for `get_customer` using section 8's request. Check that:

1. A direct result includes the definition in `app/data_access.py`.
2. The `related` list includes `get_customer_profile` in `app/customer_service.py` as a `caller`.
3. The returned code lines match the current pushed commit.

This proves a cross-file reference was extracted, resolved to a unique definition, and expanded during retrieval. It is a realistic first-pass resolver, not a full language-server-grade call graph: dynamic dispatch, overload ambiguity, reflection and complex alias resolution remain future improvements.

## 12. Run automated tests

Run from the project root:

```powershell
docker compose exec api python -m pytest -q
```

The test suite covers:

- Existing Phase 1 unified-diff line mapping.
- Language detection for supported file extensions.
- Python AST symbol/import/call extraction.
- JavaScript AST symbol/import/call extraction.
- Deterministic 1,536-dimension development embeddings.

The database-backed end-to-end acceptance test is performed by indexing and searching a real test repository as described above.

## 13. Common errors and fixes

### `401 Invalid webhook signature`
The webhook secret in GitHub App settings and `GITHUB_WEBHOOK_SECRET` in `.env` do not match. Update both to the same newly generated secret, then restart the API container.

### `401 Invalid or missing X-API-Key`
The request's `X-API-Key` header must exactly match `API_ACCESS_TOKEN` in `.env`.

### `503 Set API_ACCESS_TOKEN...`
Add `API_ACCESS_TOKEN` to `.env` and restart the API container.

### `404 Repository is not indexed yet`
Run the initial full-index endpoint before searching. Check that the repository full name is exactly `owner/repo`.

### Tree-sitter grammar download error
The first parse needs internet access. Check API container outbound connectivity and try the parse again. The named `tree_sitter_cache` volume keeps successful grammar downloads.

### `OPENAI_API_KEY is required`
Either add the API key and keep `EMBEDDING_PROVIDER=openai`, or use `EMBEDDING_PROVIDER=hashing` for local development.

### No caller/callee result
Check that the called symbol has exactly one definition in the indexed repository. Ambiguous symbol names are deliberately not auto-linked. Check the `code_references` and `code_symbols` counts in repository status.

### Existing Phase 1 inline comment stopped working
Check that the GitHub App still has Pull requests: Read and write, and that the Pull request event remains enabled. The Phase 1 reviewer still runs for `opened`, `synchronize` and `reopened` pull requests; push indexing is an additional event path.

## 14. Phase 2 completion checklist

- [ ] Tree-sitter parses all selected supported languages in the test repository.
- [ ] AST chunks have useful symbol names and accurate line ranges.
- [ ] Imports and function/method call references are stored.
- [ ] pgvector embeddings are stored for each chunk.
- [ ] PostgreSQL tsvector/GIN keyword search returns matching code.
- [ ] Hybrid search combines vector and keyword rankings.
- [ ] Existing repository can be indexed once through the secured full-index endpoint.
- [ ] A subsequent GitHub push updates only changed files and removes deleted ones.
- [ ] Searching a modified function returns the current version and cross-file caller/callee definitions accurately.
- [ ] All automated tests pass.
- [ ] Phase 1 PR inline-comment smoke test still works.

Do not start Phase 3 until these checks are verified.
