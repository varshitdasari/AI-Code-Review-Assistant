# Phase 5 Stages 5 + 6 Verification Checklist

## Stage 5 — OAuth dashboard authentication

- [ ] GitHub OAuth App callback URL exactly matches `GITHUB_OAUTH_REDIRECT_URI`.
- [ ] API `.env` has a client ID, client secret and a random session secret of at least 32 characters.
- [ ] At least one GitHub user or organization allowlist is configured.
- [ ] Empty allowlist denies all dashboard login attempts.
- [ ] OAuth state mismatch is rejected.
- [ ] An allowlisted user receives a signed `HttpOnly; SameSite=Lax` session cookie.
- [ ] In production the session cookie has `Secure`.
- [ ] A non-allowlisted GitHub account receives HTTP 403.
- [ ] `/api/v1/auth/me` returns the current user, not an access token.
- [ ] `/api/v1/auth/logout` clears the session and OAuth state cookies.
- [ ] Every `/api/v1/dashboard/*` endpoint rejects requests without a valid session in production.
- [ ] `X-API-Key` dashboard fallback works only in development and fails in production.
- [ ] Browser frontend no longer uses sessionStorage or sends `X-API-Key`.
- [ ] User chip shows GitHub identity and sign out returns to the login screen.
- [ ] Nginx includes CSP, X-Content-Type-Options, X-Frame-Options and Referrer-Policy headers.

## Stage 6 — CI endpoint and GitHub Action

- [ ] Missing/wrong Bearer secret returns 401; unset `CI_TRIGGER_SECRET` returns 503.
- [ ] Invalid owner/repo, non-positive PR number and non-40-character SHA are rejected.
- [ ] GitHub App installation is confirmed before review processing.
- [ ] Closed PRs, base repository mismatch and head SHA mismatch are rejected.
- [ ] Fork PRs are rejected when `CI_ALLOW_FORKS=false`.
- [ ] Same repo/PR/SHA replay returns the prior `review_id` and does not enqueue another review.
- [ ] Existing webhook review for the SHA is reused.
- [ ] A new request returns HTTP 202 with `review_id` and `processing` status.
- [ ] Status endpoint returns final state and severity counts.
- [ ] Rate limit returns HTTP 429 after the configured per-process threshold.
- [ ] Composite action masks `CI_TRIGGER_SECRET` and never prints it.
- [ ] Example workflow has read-only permissions and skips fork PRs.
- [ ] Action supports all five `fail-on-severity` values.
- [ ] Test PR creates/updates the expected GitHub review comments and a persisted review record.

## Build / regression

- [ ] `python -m pytest apps/api/tests/test_phase5_auth_ci.py -q`
- [ ] `python -m pytest -q` (all dependencies installed)
- [ ] `npm run test`
- [ ] `npm run build`
- [ ] `docker compose config`
- [ ] `docker compose build api dashboard`
- [ ] Real OAuth sign-in tested with an allowlisted account.
- [ ] Real same-repository PR tested via the example workflow.
- [ ] Existing webhook signature and duplicate-delivery tests still pass.
- [ ] Existing Phase 1–4 benchmark and review tests still pass.

A successful local mocked test run does not replace the final GitHub OAuth callback, PostgreSQL deployment, or real Actions workflow test.
