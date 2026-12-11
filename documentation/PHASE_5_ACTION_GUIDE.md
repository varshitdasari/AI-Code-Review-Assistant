# Phase 5 Stage 6 — CI endpoint and reusable GitHub Action

## Server configuration

Set a separate high-entropy `CI_TRIGGER_SECRET` in the API `.env`. It must not equal `API_ACCESS_TOKEN`, `GITHUB_WEBHOOK_SECRET`, or `DASHBOARD_SESSION_SECRET`. Set `CI_ALLOW_FORKS=false` unless fork access has been deliberately reviewed and enabled.

The API endpoints are:

- `POST /api/v1/ci/review` — requires `Authorization: Bearer <CI_TRIGGER_SECRET>`, validates `owner/repo`, a positive PR number and a 40-character SHA, confirms GitHub App installation and the matching open PR, persists a processing review, then schedules the existing review service.
- `GET /api/v1/ci/review/{review_id}` — requires the same Bearer secret and returns status, file/comment counts and finding counts grouped by severity.

Repeated requests for the same repository, PR number and head SHA reuse the existing review row. A previously persisted webhook review for the same SHA is reused rather than reviewing the same commit again.

## GitHub Actions configuration

Add repository secret `CI_TRIGGER_SECRET` with the exact value used by the API. Add repository variable `AI_REVIEW_API_URL` containing the publicly reachable API base URL (no trailing slash). Add `.github/actions/ai-code-review` and `.github/workflows/ai-code-review-example.yml` from this project.

The reusable composite action accepts:

- `api-url` (required)
- `trigger-secret` (required)
- `fail-on-severity` (`none`, `critical`, `high`, `medium`, `low`; defaults to `none`)

Workflow permissions are read-only (`contents: read`, `pull-requests: read`) because the server-side GitHub App performs the review comments. The action masks the trigger secret, polls the returned review ID and can fail the job at a severity threshold.

## Fork pull requests

GitHub Actions does not provide repository secrets to ordinary `pull_request` workflows from forks. The example workflow therefore skips fork PRs. Do not change it to `pull_request_target` to expose the secret to untrusted PR code. The API also rejects fork PRs by default. Enable `CI_ALLOW_FORKS=true` only after reviewing the GitHub App's cross-repository access and a safe secret-delivery strategy.

See `PHASE_5_STAGES_5_6_GUIDE.md` for the complete Windows installation and verification sequence.
