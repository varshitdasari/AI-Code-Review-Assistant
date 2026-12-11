# AI Code Review composite action

This action sends the current pull request repository, number, and head SHA to the AI Code Review Assistant CI endpoint. The API validates the GitHub App installation and PR state, then reuses the existing review service.

## Inputs

| Input | Required | Description |
|---|---|---|
| `api-url` | Yes | Public base URL of the API, without `/api/v1`. |
| `trigger-secret` | Yes | The API server's `CI_TRIGGER_SECRET`. |
| `fail-on-severity` | No | `none`, `critical`, `high`, `medium`, or `low`. Fails on that severity or higher. Defaults to `none`. |

## Example

```yaml
permissions:
  contents: read
  pull-requests: read

steps:
  - name: AI Code Review
    uses: ./.github/actions/ai-code-review
    with:
      api-url: ${{ vars.AI_REVIEW_API_URL }}
      trigger-secret: ${{ secrets.CI_TRIGGER_SECRET }}
      fail-on-severity: high
```

The secret is masked before requests are made. It is never printed or written to an artifact. The action uses the server-side GitHub App to read PR files and post comments; the workflow token has read-only permissions.

Do not call this action from `pull_request_target` to work around fork secret restrictions. GitHub does not provide repository secrets to workflows triggered by fork pull requests. The API rejects fork PRs by default; see `documentation/PHASE_5_ACTION_GUIDE.md` before explicitly enabling them.
