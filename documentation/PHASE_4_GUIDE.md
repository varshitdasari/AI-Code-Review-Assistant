# Phase 4 — Benchmark & Evaluation Guide

This guide adds a reproducible benchmark system beside the existing Phase 1–3
GitHub App. It does **not** replace the GitHub webhook, Phase 2 retrieval, or the
Phase 3 review implementation.

## 1. What Phase 4 delivers

- A versioned 50-case synthetic benchmark: 30 development cases and 20
  untouched holdout cases.
- Explicit OpenAI vs Anthropic Claude vs open-source/local model profiles.
- A `--model-config` input so every enabled model receives the same cases.
- Ground-truth Precision, Recall, and F1 as the primary objective metrics,
  with raw TP/FP/FN counts and a seeded 95% case-bootstrap confidence interval
  (1,000 resamples, fixed seed 42).
- Strict one-to-one finding matching that checks category, canonical rule family,
  file, and line location (default tolerance: ±2 lines).
- One canonical rule catalog in `benchmarks/rules.py`, including security and
  quality IDs plus prediction aliases. The reviewer prompt uses the complete
  catalog for both splits; the review prompt version is `phase4-review-v2`.
- Separate file-localization, line-localization, and end-to-end localization
  scores.
- An optional independent LLM judge that scores explanation writing quality
  only. It cannot change ground-truth TP/FP/FN or F1.
- A deterministic human audit sheet for spot-checking judge scores.
- Four-way critic/RAG ablation support.
- Raw model outputs, run metadata, CSV/JSONL data, and Markdown reports.
- Automated tests for dataset validation, matching, metrics, provider adapters,
  review orchestration, and judge-model independence.

The existing Phase 3 reviewer is left in place. The benchmark adapter reuses its
static pre-filter, Pydantic finding/critic contracts, source redaction and deterministic
evidence validator. It never imports or calls GitHub comment-publication code.
The benchmark has provider-neutral prompt text and a separate HTTP adapter so the
same corpus can be run against OpenAI-compatible, Anthropic, and local models.
It therefore measures this versioned Phase 4 benchmark adapter, not a live GitHub
webhook run or the exact Phase 3 prompt text. The existing production webhook still
uses its existing Phase 3 provider implementation. Keep this distinction explicit
when presenting results; a future shared-core refactor can make the production
webhook and benchmark invoke a single orchestration function.

## 2. Important architecture distinctions

### 2.1 Evidence gate vs critic

These are two different controls and should be described separately in a demo
or interview:

1. **Evidence gate (deterministic):** checks that the finding's file belongs to
the reviewed case, its line is marked as changed, and its quoted evidence
matches the source line after the same redaction function is applied. It checks
source grounding and localization, not whether the claimed defect is truly
exploitable or important.
2. **Critic (model-based):** reviews grounded candidate findings and decides
whether the claim is genuinely supported by the surrounding source context or
is speculative, duplicated, or contradicted by a guard/sanitizer. It is a
second semantic filter, not a replacement for the evidence gate.

Neither control replaces benchmark ground truth. The dataset evaluator remains
the source of truth for TP, FP, FN, Precision, Recall, F1, and localization.

### 2.2 Ground truth vs LLM-as-a-Judge

- **Ground truth is primary.** The objective headline score is strict
  ground-truth F1 on the holdout split.
- **LLM-as-a-Judge is secondary.** The judge scores explanation clarity,
  evidence-reference quality, actionability, conciseness, and overall
  explanation quality on a 1–5 scale. It is explicitly instructed not to judge
  detection correctness and is not given the expected findings.
- The judge profile must be a different provider/model identity from every
  enabled candidate model. The config validator rejects a judge that repeats a
  candidate's provider and model ID.
- `judge_audit.csv` is a deterministic sample for human review. Fill in
  `human_score` (1–5), then run `benchmarks.judge_audit` to calculate mean
  absolute error and agreement within one point. Do not claim judge reliability
  until this human spot-check has been completed.

### 2.3 Localization rule used for objective scoring

The default strict match requires all of these conditions:

1. Same normalized file path.
2. Same finding category (`security` or `quality`).
3. Same canonical rule family. The security and quality rule lists and
   prediction aliases come from `benchmarks/rules.py` (examples: CWE-89 →
   SQL_INJECTION; OFF_BY_ONE_ERROR → OFF_BY_ONE). The dataset loader rejects
   expected rule IDs that are not canonical entries in that file.
4. Absolute line difference less than or equal to `line_tolerance` (default 2).
5. One-to-one matching: a predicted finding cannot satisfy two expected
   findings, and an expected finding cannot be counted twice.

This is intentionally stricter than matching only the finding type. It avoids
rewarding a review that identifies a general category but points at the wrong
file or wrong area. Set `require_same_rule_id` to `false` only when conducting a
separate category-only analysis; do not quietly change the primary rule between
model runs.

Reported localization measures:

- **File localization accuracy:** correct-file matches / semantic category+rule
  matches.
- **Line localization accuracy:** strict within-tolerance matches / correct-file
  matches.
- **End-to-end localization accuracy:** strict file+line matches / semantic
  category+rule matches.

Strict F1 uses the strict matches as TP. Wrong file, wrong line outside the
configured tolerance, wrong category/rule, extra findings, and findings on
clean examples therefore affect FP/FN rather than being treated as correct.

### 2.4 Dataset split and leakage prevention

- `dev` contains 30 cases. Use it for prompt edits, confidence threshold
  changes, critic changes, and debugging.
- `holdout` contains 20 different cases. Do not tune prompts, critic behavior,
  thresholds, or model selection after reviewing holdout outcomes.
- Run every candidate model against the same selected split, dataset checksum,
  prompt versions, and evaluation settings.
- The runner refuses to execute `--split holdout` or `--split all` unless
  `--confirm-holdout` is supplied. This is a deliberate reminder to freeze the
  experiment before the final run, not a security boundary.

The total corpus is dataset version `1.1.0` and has 50 cases: 30 dev and 20
holdout, with 28 security, 12 quality, and 10 clean negative examples. Six
cases contain multiple expected findings (four dev and two holdout). Four
cases contain 15–30 lines with only selected lines marked changed. Nineteen
cases have curated `rag_context`, including six clean cases with safe guards.
The clean examples matter because a reviewer that finds everything but flags
safe code is not reliable.

The cases are short, synthetic examples rather than a broad externally curated
production benchmark. Dataset v1.1.0 includes six multi-finding cases and four
15–30-line cases with unchanged surrounding context and only selected changed
lines. RAG ablation uses fixed, curated per-case context fixtures rather than
live retrieval from pgvector; it measures the effect of supplied context, not
retrieval quality or production recall.

### 2.5 RAG ablation scope

The four ablation variants are:

| Variant | Critic | RAG context |
|---|---:|---:|
| `critic_on_rag_on` | ON | ON |
| `critic_off_rag_on` | OFF | ON |
| `critic_on_rag_off` | ON | OFF |
| `critic_off_rag_off` | OFF | OFF |

`rag_context` is a curated, versioned per-case retrieval-context fixture on
both positive and clean cases. It allows a paired experiment in which all
models receive the exact same related context, with only its presence/absence
changed. This isolates the review model's use of context. It does **not** measure live pgvector retrieval recall
or prove that production retrieval finds the best snippets. A future retrieval
benchmark can separately compare retrieved chunks with annotated relevant
chunks from a real indexed repository.

The benchmark critic is run by the tested candidate model when enabled, which
mirrors Phase 3's model-based critic. The explanation-quality judge is always a
separate profile. Candidate token/cost totals cover the review passes and critic;
judge token usage is recorded in `judge_scores.jsonl` and is separate from the
candidate comparison cost.

## 3. Project files added or updated

### New benchmark implementation

```text
benchmarks/
  __init__.py
  schemas.py                 # dataset, model-profile and evaluation contracts
  dataset_loader.py          # JSONL loading and canonical 50-case checks
  matching.py                # one-to-one semantic/file/line matching
  metrics.py                 # precision, recall, F1 and localization measures
  model_clients.py           # OpenAI-compatible + Anthropic provider adapters
  prompts.py                 # versioned review, critic and judge prompts
  review_adapter.py          # side-effect-free wrapper around Phase 3 primitives
  llm_judge.py               # independent explanation-quality judge
  reporting.py               # JSONL/CSV/Markdown reporting
  runner.py                  # command-line orchestration
  judge_audit.py             # human judge-score audit and agreement metrics
  configs/
    models.example.json      # safe template; all model profiles disabled
  reports/
    .gitkeep

datasets/phase4/
  README.md
  schema.json
  build_dataset.py           # deterministic dataset generator
  code_review_benchmark_v1.jsonl
```

### Automated tests added

```text
apps/api/tests/
  test_benchmark_dataset.py
  test_benchmark_matching.py
  test_benchmark_metrics.py
  test_benchmark_model_clients.py
  test_benchmark_review_adapter.py
  test_benchmark_runner.py
  test_benchmark_judge.py
  test_benchmark_judge_audit.py
  test_benchmark_reporting.py
```

### Existing project integration changes

- `apps/api/Dockerfile`: copies `benchmarks/` and `datasets/` into the API
  image so the runner can execute in Docker.
- `docker-compose.yml`: bind-mounts benchmark code, dataset and report output so
  local edits and generated reports remain visible on Windows.
- `.env.example`: documents provider credential variable names.
- `.gitignore` and `.dockerignore`: exclude private model config and generated
  reports from normal commits/build contexts.

No database schema migration is introduced. No Phase 1–3 application service
or webhook contract is intentionally changed.

## 4. Windows installation and merge

### 4.1 Back up the working project first

Open PowerShell:

```powershell
$ProjectPath = "C:\Projects\ai-code-review-assistant"
$BackupPath = "C:\Projects\ai-code-review-assistant-backup-before-phase4"

if (-not (Test-Path $ProjectPath)) {
    throw "Project folder not found: $ProjectPath"
}
if (Test-Path $BackupPath) {
    throw "Backup folder already exists. Choose a new backup path so it is not overwritten."
}
Copy-Item -LiteralPath $ProjectPath -Destination $BackupPath -Recurse
Test-Path $BackupPath
```

The final command should return `True`. Do not use `docker compose down -v`; it
can delete your PostgreSQL named volume.

### 4.2 Merge the Phase 4 project ZIP

Extract the supplied Phase 4 ZIP into a temporary folder. Do not extract over
your project blindly. Merge the files from the inner
`ai-code-review-assistant` folder into the existing project:

```powershell
$ZipPath = Join-Path $env:USERPROFILE "Downloads\ai-code-review-assistant-phase4.zip"
$TempPath = Join-Path $env:TEMP "ai-code-review-assistant-phase4"
$ProjectPath = "C:\Projects\ai-code-review-assistant"

if (Test-Path $TempPath) {
    Remove-Item -LiteralPath $TempPath -Recurse -Force
}
Expand-Archive -LiteralPath $ZipPath -DestinationPath $TempPath -Force
$Phase4Source = Join-Path $TempPath "ai-code-review-assistant"
Copy-Item -Path (Join-Path $Phase4Source "*") -Destination $ProjectPath -Recurse -Force
```

The supplied ZIP intentionally excludes `.env`, `.git`, `secrets/`, private
keys, virtual environments, and Python cache files. Your existing local `.env`,
Git repository and private key are not replaced by this merge. Keep the backup
until all tests have passed.

### 4.3 Confirm the new files exist

```powershell
Set-Location C:\Projects\ai-code-review-assistant

Test-Path .\benchmarks\runner.py
Test-Path .\benchmarks\metrics.py
Test-Path .\benchmarks\configs\models.example.json
Test-Path .\datasets\phase4\code_review_benchmark_v1.jsonl
Test-Path .\documentation\PHASE_4_GUIDE.md
```

Each command should return `True`.

## 5. Configure the candidate models and separate judge

### 5.1 Create your private model config

```powershell
Copy-Item .\benchmarks\configs\models.example.json .\benchmarks\configs\models.json
notepad .\benchmarks\configs\models.json
```

`models.json` is git-ignored and docker-build-ignored. It contains model names
and environment-variable names, not API keys. Never paste an API key directly
into this JSON file.

### 5.2 OpenAI candidate

Edit the first entry under `models`:

- `provider`: `openai_compatible`
- `base_url`: `https://api.openai.com/v1`
- `model`: an exact model ID available to your API account
- `api_key_env`: `OPENAI_API_KEY`
- `enabled`: `true`

The adapter uses the chat-completions JSON-object format. It is independent of
the production Phase 3 Responses API adapter. The current OpenAI API uses
`max_completion_tokens`; the profile field `max_tokens_parameter` selects
`max_tokens` only when a local OpenAI-compatible server requires that older
parameter. See the [OpenAI Chat Completions reference](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create).

### 5.3 Claude candidate

Edit the second entry:

- `provider`: `anthropic`
- `base_url`: `https://api.anthropic.com/v1`
- `model`: an exact Claude model ID available to your Anthropic account
- `api_key_env`: `ANTHROPIC_API_KEY`
- `enabled`: `true`

The adapter uses the Anthropic Messages API and asks for JSON in the system
prompt. Its response is parsed and validated by the benchmark. The sample sets
`send_temperature_parameter` to `false` because current Claude model families
may reject an explicit non-default `temperature` value; for a model version
whose API documentation supports temperature control, set it to `true` to send
`temperature: 0`. The run manifest records this per-model setting. This is a
provider-specific reproducibility exception, so mention it when interpreting
OpenAI-versus-Claude comparisons. See the [Anthropic model deprecations and
parameter notes](https://docs.anthropic.com/en/docs/about-claude/model-deprecations).

### 5.4 Open-source/local candidate

Edit the third entry for the OpenAI-compatible local endpoint. For Ollama inside
the Docker-based workflow, the example uses:

```json
{
  "provider": "openai_compatible",
  "base_url": "http://host.docker.internal:11434/v1",
  "model": "YOUR_LOCAL_MODEL_NAME",
  "api_key_env": null,
  "enabled": true,
  "json_mode": true
}
```

`host.docker.internal` lets the API container reach a service listening on the
Windows host. If you run the Python benchmark directly on Windows rather than
inside Docker, use `http://localhost:11434/v1` instead. The local service must
expose an OpenAI-compatible `/chat/completions` endpoint and support JSON mode
when `json_mode` is true. Some local servers use different model names or do
not support JSON mode; configure the profile to match that server.

### 5.5 Configure an independent judge model

Enable the separate `judge` object in `models.json`. Choose a judge whose actual
provider/model identity is different from every enabled candidate. The config
loader will reject an exact provider+model duplicate.

For example, if OpenAI GPT-X is one of your candidates, do not also set that
same model as judge. Choose a different model/version or a judge from another
provider. The judge receives the source file and generated explanations, but
not the expected ground-truth findings. It scores explanation writing quality
only.

A configured judge is optional for early development runs. For the final
Phase 4 acceptance report, configure and run the independent judge, then
complete the manual spot-check.

### 5.6 Keep keys in `.env`

Open your existing local `.env` and ensure the environment variables named by
your profile exist. For example:

```dotenv
OPENAI_API_KEY=your_actual_key_here
ANTHROPIC_API_KEY=your_actual_key_here
```

Replace the example text locally; do not commit `.env`, copy keys into JSON, or
include `.env` in project ZIPs. The local model may not require a key. Docker
Compose reads `.env` through the existing `env_file` configuration.

## 6. Dependencies and configuration summary

Phase 4 adds **no new Python package requirement**. It uses dependencies already
listed in `apps/api/requirements.txt`: `pydantic` for validated benchmark and
model schemas, `httpx` for provider HTTP calls, and the existing application
packages for static checks, redaction, finding schemas and evidence validation.
The same requirements file already includes `pytest`, `pgvector`, and
`tree-sitter-language-pack` for the existing test suite and application. Do not
install provider SDKs separately; the benchmark uses `httpx` directly.

Configuration is intentionally split into three locations:

- `.env`: private API key values; never commit or share this file.
- `benchmarks/configs/models.json`: model IDs, provider endpoints, environment
  variable *names*, enable flags, token limits and optional price assumptions.
- `benchmarks/configs/models.example.json`: safe template shipped with the ZIP;
  all candidate and judge profiles start disabled.

The example model config is deliberately not ready to send paid API requests
until you enter valid model IDs and enable the desired profiles.

## 7. Validate the dataset before any model calls

The dataset is version `1.1.0` and has exactly 50 JSONL rows: 30 `dev` and
20 `holdout`, with 28 security, 12 quality, and 10 clean cases. It includes six
multi-finding cases, four 15–30-line cases with partial `changed_lines`, and
19 cases with curated `rag_context`. The Pydantic loader checks every row,
rejects unknown expected `rule_id` values, and validates that each expected
finding points to the declared file and a changed line. Canonical validation
also checks the split, category, RAG and multi-finding minimums.

The test command in Section 8 runs these checks. Do not modify expected
findings just to improve model scores. A ground-truth edit must be evidence-
based and versioned.

## 8. Build the Docker image and run tests

From PowerShell:

```powershell
Set-Location C:\Projects\ai-code-review-assistant
docker compose up -d --build api
docker compose ps
docker compose logs --tail=100 api
```

Check the application remains healthy:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

Expected response:

```text
status
------
healthy
```

Run the complete test suite:

```powershell
docker compose exec api python -m pytest -q
```

Run only the new Phase 4 tests while diagnosing them:

```powershell
docker compose exec api python -m pytest -q apps/api/tests/test_benchmark_*.py
```

The tests use mock HTTP responses; they do not make paid LLM API calls. The
existing Phase 1–3 tests must continue passing. If a pre-existing test fails,
record it before changing any previous-phase code.

## 9. Run the development benchmark

Start with one enabled candidate profile to confirm connectivity and cost:

```powershell
docker compose exec api python -m benchmarks.runner --split dev --model-id openai-candidate
```

Use the exact `id` value from your own model config. The runner will write a
new directory under `benchmarks/reports/` and print its path.

Once one profile works, enable the Claude and open-source candidates and run
all enabled candidates on the same development cases:

```powershell
docker compose exec api python -m benchmarks.runner --split dev
```

To run the four-way critic/RAG ablation for all candidates:

```powershell
docker compose exec api python -m benchmarks.runner --split dev --run-ablations
```

The default non-ablation command uses the primary configuration (critic ON,
RAG context ON). The ablation command runs all four combinations. This multiplies
model calls, tokens, latency, and potentially cost, so first validate with one
model and a small development run.

## 10. Tune only on the development split

Use the dev output to evaluate:

- prompt clarity and rule coverage;
- `min_confidence` threshold;
- critic acceptance/rejection behavior;
- whether supplied RAG context reduces false positives or improves findings;
- provider reliability, latency and token consumption.

Do not change expected findings to accommodate model behavior. If a case's
annotation is genuinely wrong, correct the source annotation with a documented
reason, bump the dataset version, and rerun all models on the same revised
dataset.

When you modify prompts, increment the corresponding prompt version in
`benchmarks/configs/models.json`. The runner also records SHA-256 hashes of the
actual security, quality, critic, and judge prompt strings. Keep the exact config
snapshot and run reports for each experiment. The deterministic dataset can be
regenerated from its builder with `python .\datasets\phase4\build_dataset.py`;
review any change and bump `dataset_version` before using altered labels.

## 11. Freeze and run the holdout set

Before running holdout:

1. Freeze reviewer prompts and prompt versions.
2. Freeze model IDs and enabled profiles.
3. Freeze critic setting and confidence threshold.
4. Freeze line tolerance and rule matching policy.
5. Confirm that the holdout split has not been used to tune anything.

Then execute the final standard comparison:

```powershell
docker compose exec api python -m benchmarks.runner --split holdout --confirm-holdout

# Optional: all 50 cases against every enabled model, after the same freeze
docker compose exec api python -m benchmarks.runner --split all --confirm-holdout
```

To produce the four-way ablation rows on the untouched holdout set:

```powershell
docker compose exec api python -m benchmarks.runner --split holdout --confirm-holdout --run-ablations
```

Use the holdout `critic_on_rag_on` row as the main model comparison. The other
rows explain the component contributions. Do not select the best prompt by
holdout F1 and then report that same score as unbiased performance; that would
be test-set tuning.

`--split all --confirm-holdout` runs the same full 50-case corpus against every
enabled model, satisfying the full-dataset model-comparison requirement. Use it
only after freezing prompts/configuration. Do not report
its combined metric as the untouched holdout result; the 20-case holdout result
remains the headline score. A full-corpus run is useful for a single comparison
table across all 50 cases, but it includes the development set.

## 12. Understand the output files

Every run creates a unique directory:

```text
benchmarks/reports/<run_id>/
  metadata.json                 # dataset/config hashes, versions, model IDs, settings
  model_config_snapshot.json    # redacted config snapshot; contains no API key values
  case_results.jsonl             # one row per model × variant × case
  raw_outputs.jsonl              # raw model JSON responses and token/latency metadata
  judge_scores.jsonl             # explanation-quality scores from the independent judge
  judge_audit.csv                # deterministic sample with blank human_score cells
  metrics.csv                    # aggregate metrics, TP/FP/FN, and 95% F1 CIs for every variant
  model_comparison.csv           # candidate models, primary critic+RAG configuration
  ablation.csv                   # critic/RAG factorial comparison
  report.md                      # human-readable comparison and interpretation notes
  summary.json                   # machine-readable report summary
```

`metrics.csv`, `model_comparison.csv`, and `ablation.csv` show raw TP/FP/FN
counts beside Precision/Recall/F1. They also include the seeded 95% percentile
bootstrap interval for F1, resampling complete cases 1,000 times with seed 42.
`model_comparison.csv` sorts models by strict F1, then precision and recall.
The main metric is strict ground-truth F1. Judge scores are shown separately
and cannot affect it. Confidence intervals describe uncertainty across this
small case sample; they are not proof that small differences between models
are meaningful.

`metadata.json` records the SHA-256 of the dataset and model configuration,
model names/versions, configured temperature 0, per-profile temperature
parameter behavior, prompt versions and prompt hashes, line tolerance, minimum
confidence, Python version, and Git commit when available. For model profiles
with `send_temperature_parameter: false`, the API omits the parameter rather
than sending zero; this is recorded explicitly in the model config snapshot.
Raw response text is stored to support audit/debugging. Use only synthetic or approved source code
in evaluation datasets because those outputs are persisted in reports.

## 13. Human spot-check of the judge

Open the run's `judge_audit.csv` in Excel. Review each finding explanation and
enter your independent human score from 1 to 5 in `human_score`. Optionally add
context to `human_notes`. Do not edit `judge_score`.

Then run:

```powershell
docker compose exec api python -m benchmarks.judge_audit /workspace/benchmarks/reports/YOUR_RUN_ID/judge_audit.csv
```

The tool reports:

- `n`: number of rows with both human and judge scores;
- `mae`: mean absolute error between judge and human scores;
- `within_one_point`: fraction with absolute error no greater than 1;
- `exact_agreement`: fraction with exactly equal scores.

The judge should be described as a useful secondary signal, not an objective
truth source. Keep the filled CSV with the run artifacts.

## 14. Troubleshooting

### `models.json` not found

Create it from the example:

```powershell
Copy-Item .\benchmarks\configs\models.example.json .\benchmarks\configs\models.json
```
Enable at least one candidate profile and fill in exact model IDs.

### Missing API key environment variable

Check that the key's environment variable name in `models.json` exactly matches
a variable in your local `.env`, then recreate the API container if the key was
added after it was started:

```powershell
docker compose up -d --force-recreate api
```
Never print the key in a terminal transcript or add it to a JSON config.

### HTTP 401 / 403

Check the API key, account/model permissions, endpoint URL and model ID. The
runner does not log response bodies because those may echo code or prompt data.

### HTTP 404

Check the endpoint path and provider type. OpenAI-compatible profiles append
`/chat/completions`; Anthropic profiles append `/messages`. `base_url` should
normally end at `/v1`, not at a resource path.

### HTTP 429 / 503 / timeout

The run records the failed stage and continues to the next case. A failed
security or quality pass discards partial LLM findings for that case and keeps
the deterministic static fallback, matching the conservative production
fallback. A critic failure keeps static findings only. Re-run only after fixing
the provider issue, and retain both run directories. Do not silently delete
failed cases from the report.

### Local/open-source endpoint cannot be reached from Docker

Use `host.docker.internal` instead of `localhost` when the inference server runs
on Windows and the runner is inside Docker. Confirm the service listens on a
host interface reachable from Docker and exposes the `/v1/chat/completions`
route. When running the benchmark directly on Windows, use `localhost`.

### JSON parsing or structured output error

Check that the model supports JSON mode. For an OpenAI-compatible profile,
`json_mode` can be set to `false`, but the model must still follow the prompt's
JSON-only response contract. For Claude, the Messages API response is parsed
from its text content and must contain a JSON object.

### Existing tests fail after image rebuild

Run the Phase 4 tests separately and then the pre-existing test suite. Do not
edit Phase 1–3 files to make a Phase 4 test pass. Capture the failing test,
container logs, and exact command first.

## 15. Limitations and future extensions

- The cases are short and synthetic, not a broad externally curated production
  benchmark. Strong external claims require a larger, independently curated
  benchmark with diverse projects/languages and adjudicated labels.
- RAG uses fixed, curated per-case context rather than live retrieval from
  pgvector. These ablations measure the effect of supplied context, not live
  retrieval recall or production retrieval quality.
- The initial RAG ablation uses curated context fixtures, not live PostgreSQL
  retrieval. Live retrieval quality needs a separate corpus indexed into the
  existing Phase 2 store and relevance labels for retrieved chunks.
- Provider-side model aliases and serving stacks can change. Temperature 0 where supported, per-provider parameter settings, config hashes,
  prompt versions, raw outputs and response fingerprints improve reproducibility,
  but hosted API outputs are not guaranteed bit-for-bit stable.
- Estimated cost is left blank unless explicit input/output token prices are
  supplied in the model profiles. Do not assume prices from an old report.
- Localization tolerance is configurable. Keep it fixed across model rows and
  report the chosen value.

## 16. Phase 4 acceptance checklist

- [ ] 50 cases load and validate: 30 dev + 20 holdout.
- [ ] 28 security, 12 quality and 10 clean negative cases are present.
- [ ] Every expected finding points to its correct file and changed line.
- [ ] Existing Phase 1–3 tests still pass.
- [ ] New Phase 4 automated tests pass.
- [ ] OpenAI candidate runs on the selected split.
- [ ] Claude candidate runs on the exact same split.
- [ ] Open-source/local candidate runs on the exact same split.
- [ ] Ground-truth strict Precision, Recall, F1 and localization scores are reported.
- [ ] Independent judge uses a different model from the candidate models.
- [ ] A human spot-check has been completed and agreement calculated.
- [ ] Four critic/RAG ablation combinations are reported.
- [ ] Final holdout run occurs only after prompt/model/critic freeze.
- [ ] Dataset/config hashes, prompt versions, model IDs and raw outputs are saved.
- [ ] No credentials or private keys are included in reports or ZIP files.

**Phase 4 is ready for final review only after the holdout comparison, ablation,
judge audit, and backward-compatibility tests have all been verified.**
