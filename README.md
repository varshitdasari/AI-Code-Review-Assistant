# AI-Powered Code Review Assistant

An AI-assisted GitHub App and private company workspace for reviewing pull requests, indexing repository code, evaluating review quality, and collaborating with an engineering team.

The project is built around a **FastAPI backend**, **PostgreSQL with pgvector**, **Redis**, a **React + TypeScript dashboard**, **Tree-sitter code intelligence**, and a **GitHub App**. It combines automated pull-request review with a private team workspace that provides individual accounts, role-based access, repository permissions, chat, and online/offline presence.

## Project status and links

- **Status:** Completed — Phases 1–6 have been implemented, and the project owner has confirmed successful operation in their environment.
- **GitHub profile:** [@varshitdasari](https://github.com/varshitdasari)
- **LinkedIn:** [Add your LinkedIn profile URL](https://www.linkedin.com/) — replace this destination with your exact public profile before publishing the repository.
- **Repository:** This README is intended to live at the root of the `ai-code-review-assistant` repository.

> Before making the repository public, confirm that the GitHub repository URL, LinkedIn URL, screenshots/demo links, and chosen license are correct. No license is assumed by this README.

> **Deployment note:** A local Docker Compose deployment is a controlled single-host setup; it should not be treated as a fully managed, high-availability production platform without the additional controls in [Production and security considerations](#production-and-security-considerations).

---

## Contents

- [Project status and links](#project-status-and-links)
- [1. Project goals](#1-project-goals)
- [2. Main capabilities](#2-main-capabilities)
- [3. Architecture overview](#3-architecture-overview)
- [4. Phase-by-phase implementation](#4-phase-by-phase-implementation)
- [5. Technology stack](#5-technology-stack)
- [6. Workspace roles and access](#6-workspace-roles-and-access)
- [7. Authentication and security](#7-authentication-and-security)
- [8. Team chat and presence](#8-team-chat-and-presence)
- [9. Important API routes](#9-important-api-routes)
- [10. Repository structure](#10-repository-structure)
- [11. Local setup and startup](#11-local-setup-and-startup)
- [12. First workspace owner and team onboarding](#12-first-workspace-owner-and-team-onboarding)
- [13. GitHub App and pull-request workflow](#13-github-app-and-pull-request-workflow)
- [14. CI integration](#14-ci-integration)
- [15. Benchmarking and evaluation](#15-benchmarking-and-evaluation)
- [16. Database and persistence](#16-database-and-persistence)
- [17. Testing and verification](#17-testing-and-verification)
- [18. Operations and backups](#18-operations-and-backups)
- [19. Production and security considerations](#19-production-and-security-considerations)
- [20. Known boundaries and interpretation notes](#20-known-boundaries-and-interpretation-notes)
- [21. Detailed project documentation](#21-detailed-project-documentation)
- [22. Recommended future hardening](#22-recommended-future-hardening)

---

## 1. Project goals

The project was developed to provide an automated, evidence-based code review system that can be used by an engineering team.

The main goals are to:

1. Receive GitHub pull-request and push events securely.
2. Parse code changes and publish review comments at the correct changed lines.
3. Understand repository structure instead of reviewing each changed file in isolation.
4. Detect security and quality issues using static checks and optional LLM review passes.
5. Reduce unsupported or incorrectly localized findings with evidence validation and critic checks.
6. Measure review quality using a repeatable benchmark rather than relying only on subjective demonstrations.
7. Persist review history and make results accessible through a dashboard.
8. Run reviews from both GitHub webhooks and a protected GitHub Actions integration.
9. Provide a private company workspace with individual employee accounts, access permissions, team chat, and administrator presence monitoring.

## 2. Main capabilities

### Automated pull-request review

- GitHub App webhook integration.
- HMAC-SHA256 webhook signature validation.
- Duplicate delivery protection using the GitHub delivery ID.
- Unified diff parsing with changed-line mapping.
- Repository indexing and retrieval of related code.
- Static security pre-filtering.
- Separate Security and Quality review passes when an LLM provider is enabled.
- Structured finding validation using Pydantic schemas.
- Deterministic source-evidence validation and a separate critic stage.
- GitHub inline review comments and suggestion-formatted comments.

### Repository code intelligence

- Tree-sitter-based syntax parsing for supported languages.
- AST-aware code chunks with symbol names and source line ranges.
- Symbol, import, and call/reference extraction.
- PostgreSQL full-text search combined with pgvector similarity search.
- Initial repository indexing and incremental updates on push events.
- Related caller/callee context for cross-file review.

### ReviewOps dashboard and reporting

- Overview and review metrics.
- Pull-request review history and finding details.
- Repository and hotspot views.
- Benchmark evaluation reports, split-aware trends, invalid-run handling, and run details.
- Authenticated dashboard access.
- Protected CI trigger and status endpoints.

### Private company workspace

- Owner-created company workspace.
- Individual username/email and password accounts.
- Mandatory authenticator-app TOTP verification.
- Invitations, member lifecycle management, and session controls.
- Owner, Workspace Admin, Reviewer, and Viewer roles.
- Repository-level permissions.
- Shared channels, private channels, one-to-one DMs, and small group DMs.
- Durable chat history and WebSocket message delivery.
- Admin online/offline and last-seen monitoring.
- Workspace audit events.

---

## 3. Architecture overview

### Pull-request review flow

```mermaid
flowchart TD
    A[GitHub pull_request or push event] --> B[FastAPI webhook endpoint]
    B --> C[Verify HMAC signature]
    C --> D[Check delivery ID for duplicates]
    D --> E{Event type}
    E -->|push| F[Incremental repository indexing]
    E -->|pull_request| G[Fetch PR files and unified diff]
    G --> H[Parse changed files and line ranges]
    H --> I[Static security pre-filter]
    I --> J[Hybrid code retrieval]
    J --> K[Security and Quality review passes]
    K --> L[Pydantic output validation]
    L --> M[Evidence validation and critic]
    M --> N[Map accepted findings to changed lines]
    N --> O[Publish GitHub review comments]
    N --> P[Best-effort redacted persistence]
    P --> Q[(PostgreSQL)]
```

The existing review service remains the single review pipeline used by the webhook path and the CI trigger path. The Phase 5 persistence integration is best-effort: a persistence failure must not rewrite accepted findings or prevent GitHub comment publication.

### Private workspace and collaboration flow

```mermaid
flowchart TD
    U[Workspace member browser] --> N[Nginx dashboard origin]
    N --> R[React and TypeScript dashboard]
    N --> API[FastAPI workspace APIs]
    R -->|same-origin session cookie and CSRF header| API
    API --> PG[(PostgreSQL)]
    API --> REDIS[(Redis)]
    R <-->|authenticated WebSocket| API
    API <-->|Pub/Sub and presence heartbeats| REDIS
    API -->|workspace messages and access records| PG
```

### Main runtime services

| Service | Responsibility |
|---|---|
| `api` | FastAPI webhook, indexing, review, dashboard, CI, workspace-auth, access-control, chat, and WebSocket endpoints. |
| `dashboard` | React dashboard served by an unprivileged Nginx container; proxies API and WebSocket traffic. |
| `postgres` | Application data, repository index, vector/full-text search data, reviews, findings, workspace records, and chat history. |
| `redis` | Live chat fan-out and connection-based presence tracking. |

The Compose configuration retains the named `postgres_data` and `tree_sitter_cache` volumes. The local Compose file publishes service ports on loopback by default.

---

## 4. Phase-by-phase implementation

### Phase 1 — Core infrastructure and GitHub App integration

**Purpose:** establish a working GitHub App backend and deliver line-accurate pull-request comments.

**Implemented components:**

- Monorepo layout for the API and shared packages.
- Docker Compose services for FastAPI, PostgreSQL/pgvector, and Redis.
- GitHub App webhook endpoint at `POST /webhooks/github`.
- HMAC-SHA256 signature verification using constant-time comparison.
- GitHub delivery ID tracking to prevent duplicate webhook processing.
- Unified diff parser in `packages/diff_parser`.
- Mapping from diff positions to actual new-file line numbers.
- Pull-request file retrieval and inline review-comment publication.
- A deterministic review marker for integration smoke tests.

**Important note:** the `AI_REVIEW_TEST` marker is a deterministic test mechanism. It is not a vulnerability detector and must not be presented as one.

**Expected flow:** a supported pull-request event reaches the webhook, the signature and delivery ID are checked, the diff is parsed, and the review result is posted to the corresponding changed line in GitHub.

### Phase 2 — AST chunking and hybrid code RAG

**Purpose:** give the review engine repository context beyond the changed lines in the current pull request.

**Implemented components:**

- Tree-sitter parsing for supported source languages.
- AST-aware code chunking and source line-range tracking.
- Symbol, import, and call/reference extraction.
- Storage of indexed repository metadata and code chunks in PostgreSQL.
- Vector search using pgvector.
- PostgreSQL full-text search using `tsvector` and GIN indexing.
- Hybrid retrieval combining vector and keyword results.
- Incremental indexing after GitHub push events.
- Cross-file related-symbol retrieval for caller/callee context.
- Secured indexing and search API endpoints using `X-API-Key`.

**Embedding configuration:** the default `hashing` provider is a deterministic development fallback. It is not a neural semantic embedding model. The optional OpenAI embedding provider can be configured through environment variables; re-index the repository after changing embedding providers or embedding dimensions.

**Expected benefit:** the review pipeline can retrieve related functions and symbols from elsewhere in the repository when a changed function depends on, calls, or is called by other code.

### Phase 3 — Multi-pass review and critic engine

**Purpose:** improve finding quality and reject claims that are unsupported by source evidence.

**Implemented components:**

- Static pre-filter rules for patterns such as dynamic SQL construction, hardcoded credentials, and request-controlled file paths.
- Separate Security and Quality LLM review passes when enabled.
- Pydantic validation of structured model outputs.
- Context retrieval from the Phase 2 index when available.
- Redaction of credential-like evidence before external model calls.
- Deterministic evidence validation.
- A separate critic stage for semantic false-positive filtering.
- Changed-line localization checks.
- GitHub suggestion formatting for supported findings.

**Evidence gate vs critic:** these are different controls. The evidence gate deterministically checks that a finding is tied to the reviewed file, changed line, and source evidence. The critic evaluates whether the finding is genuinely supported by the surrounding code and is not speculative, duplicated, or contradicted by a guard. Neither replaces the objective benchmark ground truth introduced in Phase 4.

**LLM privacy:** the review LLM provider is disabled by default in the supplied settings. Enabling an external provider can send source context to that provider. Review your provider, data-handling requirements, and environment configuration before enabling it for private repositories.

### Phase 4 — Benchmark and evaluation system

**Purpose:** evaluate review performance with a repeatable dataset and explicit scoring rules.

**Implemented benchmark:**

- Versioned synthetic benchmark dataset `1.1.0` with 50 cases.
- 30 development cases and 20 holdout cases.
- Dataset composition: 28 security cases, 12 quality cases, and 10 clean negative examples.
- Candidate model profiles for OpenAI-compatible, Anthropic, and local/open-source compatible endpoints.
- Strict one-to-one expected/predicted finding matching.
- Precision, Recall, and F1 as primary objective metrics.
- File, line, and end-to-end localization metrics.
- Seeded bootstrap confidence intervals for case-level F1.
- Optional independent LLM-as-a-Judge for explanation quality.
- Human judge audit sheet and agreement/MAE reporting.
- Four-way critic/RAG ablation support.
- JSON, JSONL, CSV, and Markdown reporting artifacts.

**Scoring rules:** strict matching considers normalized file path, finding category, canonical rule family, and line location. The default line tolerance is ±2 lines. One predicted finding cannot match more than one expected finding.

**Split discipline:** use `dev` for prompt, threshold, and configuration iteration. Keep `holdout` untouched until the evaluation configuration is frozen. The benchmark runner requires explicit confirmation for holdout/all runs.

**Judge separation:** the explanation-quality judge is separate from the candidate model identities and scores qualities such as clarity and actionability. It does not determine TP/FP/FN, Precision, Recall, or F1.

**Ablation interpretation:** the RAG ablation uses fixed curated per-case context fixtures. It measures the effect of supplying that context to the review model; it does not directly measure live pgvector retrieval recall or prove that production retrieval always returns the best snippets.

**Dataset limitation:** the benchmark is a synthetic, versioned evaluation set. It is useful for controlled comparisons but is not a substitute for testing against a broad, independently curated collection of real production repositories and vulnerabilities.

### Phase 5 — ReviewOps dashboard, persistence, authentication, and CI

**Purpose:** make review history and evaluation results accessible and connect the same review service to CI.

Phase 5 was delivered in seven stages:

| Stage | Implementation |
|---|---|
| 1 | React Router pages, lazy loading, TanStack Query, loading/error/empty states, and frontend tests. |
| 2 | Evaluation validity flags, separate development/holdout trends, filters, pagination, and safe run-detail access. |
| 3 | `PRReview` and `ReviewFinding` persistence, additive Alembic migration, redaction, idempotency, and dashboard aggregation APIs. |
| 4 | Dashboard pages connected to real review, finding, hotspot, repository, and evaluation data. |
| 5 | GitHub OAuth, signed HttpOnly sessions, CSRF state, user/org allowlists, protected dashboard endpoints, and security headers. |
| 6 | Separate-secret-protected CI trigger/status endpoints, GitHub PR/SHA/installation preflight, reusable composite GitHub Action, and example workflow. |
| 7 | Docker health checks, dependency ordering, Alembic files in the API image, unprivileged Nginx runtime, reproducible frontend lockfile workflow, deployment docs, and clean release packaging/scanning. |

**Dashboard areas:**

- Overview — review and finding summary metrics.
- Reviews — searchable/paginated pull-request review history and detail.
- Hotspots — files with recurring findings.
- Evaluations — benchmark report trends, run details, and validity filtering.
- Repositories — indexed repository and review information.

**Persistence safety:** accepted findings are redacted and persisted idempotently. The persistence hook is best-effort and is not allowed to block GitHub comments or change the accepted finding set.

**CI safety:** the CI endpoint uses a separate `CI_TRIGGER_SECRET` bearer credential. It validates repository/pull-request/SHA data against GitHub and reuses the existing review service. Fork pull requests are rejected by default. The example workflow avoids exposing secrets to untrusted fork code.

**Authentication transition:** Phase 5 introduced GitHub OAuth for the ReviewOps dashboard. Phase 6 adds the private workspace username/password + TOTP login and makes that workspace session the main dashboard authentication flow. The Phase 5 GitHub OAuth routes remain in the backend; do not confuse the legacy OAuth session with the workspace session.

### Phase 6 — Private company workspace

**Purpose:** add individual employee accounts, granular access, and collaboration around the existing code-review application.

Phase 6 was delivered in six stages, combined into three implementation packages to reduce installation steps:

| Stage | Implementation |
|---|---|
| 1 | Workspace schema and security primitives: workspace, users, memberships, sessions, invitations, recovery codes, repository permission foundation, and audit records. |
| 2 | Owner bootstrap, username/email + password login, mandatory TOTP MFA, recovery codes, invitations, session management, and account lifecycle. |
| 3 | Server-side role enforcement, repository-level permissions, authorization on protected APIs, and audit logging. |
| 4 | Team chat backend, public/private channels, DMs, persistent history, WebSocket delivery, and Redis presence. |
| 5 | Workspace sign-in/onboarding UI, member/admin screens, security settings, chat UI, and presence display. |
| 6 | Integration, readiness checks, security hardening, backup support, Docker/Nginx configuration, and deployment verification guide. |

**Workspace scope:** the first release targets one private company workspace. The database includes workspace scoping, but this implementation should not be represented as a fully audited multi-tenant SaaS platform without a separate tenant-isolation review.

---

## 5. Technology stack

| Area | Technology |
|---|---|
| Backend API | Python, FastAPI, Uvicorn |
| Data validation | Pydantic v2 |
| ORM and migrations | SQLAlchemy 2.x, Alembic |
| Primary database | PostgreSQL 16 |
| Vector search | pgvector |
| Keyword search | PostgreSQL full-text search (`tsvector`, GIN) |
| Live messaging and presence | Redis 7, Redis Pub/Sub, WebSockets |
| Code parsing | Tree-sitter / `tree-sitter-language-pack` |
| GitHub integration | GitHub App, webhooks, GitHub API |
| LLM review | Configurable external review provider; disabled by default in `.env` settings |
| Frontend | React 19, TypeScript, Vite |
| Frontend routing/data | React Router, TanStack Query |
| UI and charts | Tailwind CSS, Recharts, Lucide React |
| Frontend tests | Vitest, Testing Library, jsdom |
| Backend tests | pytest |
| Runtime and packaging | Docker, Docker Compose, Nginx |
| CI integration | GitHub Actions composite Action |

Version constraints and exact frontend dependency versions are maintained in the project dependency files. Refer to those files rather than assuming this table is a lockfile.

---

## 6. Workspace roles and access

The first workspace supports four roles:

| Role | Responsibilities |
|---|---|
| `owner` | Sole workspace owner. Full control, including ownership-sensitive actions and workspace administration. |
| `workspace_admin` | Manage normal members, invitations, access, repository permissions, presence, and audit records within the role's allowed operations. |
| `reviewer` | Work with repositories explicitly granted by the workspace owner/admin and participate in team chat. |
| `viewer` | Read authorized workspace/repository content. Chat is read-only; the API rejects message writes. |

### Repository access levels

Repository-level permissions are stored per workspace member and repository. The access model supports read, write, and admin access levels. Reviewers and viewers only see repositories granted to them. Owner/admin roles can administer workspace repositories.

**Security rule:** frontend visibility is not authorization. Every protected operation must be checked by the API, even if a button or navigation link is hidden in React.

---

## 7. Authentication and security

### Account authentication

- Each employee has an individual account.
- Login uses username/email and password.
- Password hashes use Argon2id; raw passwords are not stored.
- Authenticator-app TOTP MFA is required for the owner and invited members.
- TOTP secrets are encrypted at rest using AES-GCM and a dedicated environment key.
- Recovery codes are one-time-use and stored as hashes.
- Invitation, session, MFA-challenge, and recovery tokens are not stored as raw token values.

### Browser session protection

- Workspace sessions use server-side session records and an HttpOnly cookie.
- Cookie settings use SameSite=Lax and Secure in production.
- State-changing cookie-authenticated requests require the CSRF cookie/header pair.
- Password changes rotate the current session and revoke other active sessions.
- Users can list/revoke sessions through the workspace account controls.
- Session duration and invitation lifetime are configurable in the API settings.

### Other credential boundaries

Keep these credentials separate:

- `GITHUB_WEBHOOK_SECRET` — validates GitHub webhook signatures.
- `API_ACCESS_TOKEN` — protects the repository indexing/search API endpoints.
- `DASHBOARD_SESSION_SECRET` — legacy Phase 5 GitHub OAuth dashboard sessions.
- `WORKSPACE_BOOTSTRAP_TOKEN` — one-time first-owner setup token; remove it after owner setup succeeds.
- `WORKSPACE_ENCRYPTION_KEY` — base64-encoded 32-byte key for encrypting TOTP secrets.
- `WORKSPACE_AUTH_SECRET` — workspace authentication/session signing material.
- `CI_TRIGGER_SECRET` — machine-to-machine GitHub Actions trigger credential.

Never place secrets in React/Vite environment variables, source code, screenshots, logs, or committed `.env` files. Keep `.env`, `secrets/`, private keys, and local model configuration out of release archives.

---

## 8. Team chat and presence

### Chat features

- Default shared channels: `#general`, `#engineering`, `#reviews`, and `#announcements`.
- Additional public channels.
- Private channels with membership-based visibility.
- One-to-one direct messages.
- Small group direct messages.
- Message history with sender and timestamp metadata.
- WebSocket delivery with reconnect support in the dashboard.

### Message and presence architecture

- PostgreSQL stores durable messages and conversation metadata.
- Redis Pub/Sub distributes new messages to connected participants.
- Redis heartbeats track active authenticated connections and expire after the configured presence TTL.
- WebSocket routes validate the authenticated workspace session and browser Origin; channel connections also validate membership.

### Presence behavior and privacy

- Owner/admin users can view online/offline and last-seen information.
- Presence is based on active authenticated connections and heartbeat expiry. It is not proof that a person is actively reading or working in the app.
- Private-channel and DM messages are accessible only to participants.
- Administrators do **not** receive a message-reading bypass merely because they are administrators.

---

## 9. Important API routes

The following are the principal routes and route families. The OpenAPI page at `/docs` is intended for development use; keep it protected or disabled according to your deployment policy.

| Route | Purpose |
|---|---|
| `POST /webhooks/github` | GitHub webhook receiver for supported pull-request and push events. |
| `GET /health` | Liveness check for the API process. |
| `GET /health/ready` | Readiness check for PostgreSQL and Redis. |
| `POST /api/v1/index/repository` | Secured full repository indexing endpoint (`X-API-Key`). |
| `POST /api/v1/search` | Secured hybrid code search endpoint (`X-API-Key`). |
| `/api/v1/dashboard/*` | Authenticated ReviewOps dashboard data endpoints. |
| `/api/v1/auth/*` | Phase 5 GitHub OAuth/session endpoints retained in the API. |
| `/api/v1/ci/review` | Protected CI review trigger endpoint. |
| `/api/v1/ci/review/{review_id}` | CI review status lookup. |
| `/api/v1/workspace-auth/*` | Workspace bootstrap, login, MFA, invitations, account, session, and member endpoints. |
| `/api/v1/workspace/*` | Workspace role, repository permission, and audit endpoints. |
| `/api/v1/workspace/chat/*` | Channel, people, direct-message, message-history, and presence endpoints. |
| `/ws/workspace/presence` | Authenticated presence WebSocket. |
| `/ws/workspace/chat/{channel_id}` | Authenticated channel chat WebSocket. |

### Useful local URLs

- Dashboard: `http://localhost:3000`
- API: `http://localhost:8000`
- API liveness: `http://localhost:8000/health`
- API readiness: `http://localhost:8000/health/ready`
- API OpenAPI docs: `http://localhost:8000/docs` (development only)

---

## 10. Repository structure

The following is the intended clean repository layout. Phase-specific guides are kept under `documentation/` rather than duplicated at the repository root. The dashboard's React source is under `apps/dashboard/src/`: shared components live in `apps/dashboard/src/components/` (including `WorkspaceEntry.tsx`), API helpers in `apps/dashboard/src/lib/`, screens in `apps/dashboard/src/pages/`, and test setup in `apps/dashboard/src/test/`.

```text
ai-code-review-assistant/
├── .github/
│   ├── actions/ai-code-review/       # Reusable composite GitHub Action
│   └── workflows/                    # Example GitHub Actions workflow
├── apps/
│   ├── api/
│   │   ├── alembic/                  # Versioned database migrations
│   │   ├── app/
│   │   │   ├── api/v1/               # GitHub OAuth, CI, dashboard, workspace APIs
│   │   │   ├── database/              # SQLAlchemy models and session setup
│   │   │   ├── integrations/github/   # GitHub App client and authentication
│   │   │   ├── schemas/               # Pydantic request/response contracts
│   │   │   └── services/              # Review, indexing, retrieval, critic, workspace services
│   │   ├── tests/                    # API, parser, benchmark, auth, chat, persistence tests
│   │   ├── Dockerfile
│   │   └── requirements.txt
│   └── dashboard/
│       ├── src/
│       │   ├── components/            # Shared UI; e.g. WorkspaceEntry.tsx, Sidebar.tsx
│       │   ├── lib/                   # API client and query-client helpers
│       │   ├── pages/                 # Overview, Reviews, Evaluations, Team, Chat, etc.
│       │   ├── test/                  # Shared frontend test setup/helpers
│       │   ├── App.tsx
│       │   ├── main.tsx
│       │   ├── styles.css
│       │   └── types.ts
│       ├── Dockerfile
│       ├── nginx.conf
│       ├── package.json
│       └── package-lock.json          # Generate/commit with prepare_dashboard_lock.ps1
├── benchmarks/                       # Dataset loading, model adapters, scoring, judge, reports
├── datasets/
│   └── phase4/                       # Versioned synthetic benchmark corpus
├── documentation/
│   ├── PHASE_2_GUIDE.md
│   ├── PHASE_3_GUIDE.md
│   ├── PHASE_4_GUIDE.md
│   ├── PHASE_4_VERIFICATION.md
│   ├── PHASE_5_GUIDE.md
│   ├── PHASE_5_ARCHITECTURE.md
│   ├── PHASE_5_ACTION_GUIDE.md
│   ├── PHASE_5_STRUCTURE.md
│   ├── PHASE_5_VERIFICATION.md
│   └── phase6/
│       ├── PHASE_6_GUIDE.md
│       ├── PHASE_6_STAGES_1_2_GUIDE.md
│       ├── PHASE_6_STAGES_1_2_VERIFICATION.md
│       ├── PHASE_6_STAGES_3_4_GUIDE.md
│       ├── PHASE_6_STAGES_3_4_VERIFICATION.md
│       ├── PHASE_6_STAGES_5_6_GUIDE.md
│       └── PHASE_6_STAGES_5_6_VERIFICATION.md
├── packages/
│   ├── diff_parser/                  # Unified diff and changed-line mapping
│   └── code_intelligence/            # Tree-sitter AST and symbol/reference extraction
├── scripts/
│   ├── backup_workspace.ps1
│   ├── phase6_bootstrap_owner.ps1
│   ├── prepare_dashboard_lock.ps1
│   ├── package_release.py
│   └── scan_release.py
├── .env.example
├── .gitignore
├── alembic.ini
├── docker-compose.yml
├── README.md
└── README_DEPLOYMENT.md
```

`package-lock.json` is required by the dashboard Docker build (`npm ci`). Generate it with the supplied PowerShell script if it is absent, then review and commit the generated lockfile. Keep the actual `.env`, private keys, and local credentials out of the repository.

---

## 11. Local setup and startup

### Prerequisites

- Windows 10/11 or another supported Docker host.
- Docker Desktop with Docker Compose v2.
- Git.
- Node.js/npm with registry access for generating/verifying the dashboard lockfile.
- A GitHub App installed on the repositories to be reviewed.
- GitHub webhook URL reachable by GitHub.
- LLM provider credentials only if external LLM review or model benchmarking is enabled.

### Step 1 — Obtain the project and preserve local data

Open PowerShell in the project root:

```powershell
Set-Location C:\Projects\ai-code-review-assistant
```

Before updating or rebuilding, create a backup of the source tree and database. Preserve the existing `.env`, the GitHub App private key, and any local benchmark configuration. Do not merge a release archive over those private files.

### Step 2 — Configure the environment

Create `.env` from the supplied template if it does not already exist:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set the required values for the services and integrations you enable. Important configuration groups include:

| Configuration | Purpose |
|---|---|
| `POSTGRES_*`, `DATABASE_URL` | PostgreSQL connection and database credentials. |
| `REDIS_URL` | Redis connection. |
| `GITHUB_APP_ID`, `GITHUB_PRIVATE_KEY_PATH`, `GITHUB_WEBHOOK_SECRET` | GitHub App and webhook verification. |
| `API_ACCESS_TOKEN` | Protect indexing and search API calls. |
| `WORKSPACE_BOOTSTRAP_TOKEN` | One-time first-owner bootstrap. |
| `WORKSPACE_ENCRYPTION_KEY` | Base64-encoded 32-byte TOTP encryption key. |
| `WORKSPACE_AUTH_SECRET` | Workspace authentication/session secret. |
| `CI_TRIGGER_SECRET` | Separate GitHub Actions CI trigger secret. |
| `REVIEW_LLM_PROVIDER`, `OPENAI_API_KEY` | Optional external LLM review configuration. |
| `EMBEDDING_PROVIDER`, `OPENAI_API_KEY` | Optional neural embedding configuration. |

The template and `apps/api/app/config.py` are the source of truth for all supported variables and defaults. Use fresh, high-entropy values for secrets. Do not reuse one secret for multiple purposes.

Keep the GitHub App private key at the configured path; the Compose file mounts `secrets/github-app-private-key.pem` read-only by default.

**Source-control hygiene:** `.gitignore` excludes `.env` files (while allowing `.env.example`) and the `secrets/` directory. Keep private GitHub App keys (`.pem` files), real credentials, production tokens, and local model configuration out of Git history and release ZIPs. If a private key is stored outside `secrets/`, explicitly ignore that path or `*.pem` pattern. Check `git status --ignored` and inspect release archives before publishing. Never paste secret values into issues, chat, screenshots, or logs.

### Step 3 — Generate and verify the dashboard lockfile

The dashboard Docker build uses `npm ci`, which requires a real `apps/dashboard/package-lock.json` consistent with `package.json`. If the lockfile is missing or needs to be regenerated, run:

```powershell
.\scripts\prepare_dashboard_lock.ps1
```

Review and commit the generated lockfile. Do not fabricate the lockfile or replace the Docker build's `npm ci` with an unpinned install.

### Step 4 — Validate Compose and start database/cache

```powershell
docker compose config
docker compose up -d postgres redis
docker compose ps
```

Confirm PostgreSQL and Redis report healthy before proceeding.

### Step 5 — Build the API and dashboard

```powershell
docker compose build api dashboard
```

### Step 6 — Apply database migrations

```powershell
docker compose run --rm api python -m alembic -c alembic.ini upgrade head
docker compose run --rm api python -m alembic -c alembic.ini current
```

The migration chain includes the additive review persistence and workspace schema/access/chat changes. Keep the database backup until the upgrade and regression checks have passed.

### Step 7 — Start the application

```powershell
docker compose up -d api dashboard
docker compose ps
docker compose logs --tail=100 api
docker compose logs --tail=100 dashboard
```

Open `http://localhost:3000` for the dashboard.

> **Data warning:** do not run `docker compose down -v` during normal upgrades. The `-v` option removes named volumes, including the PostgreSQL data volume.

---

## 12. First workspace owner and team onboarding

### Bootstrap the first owner (once only)

If an owner account has not already been created, ensure the one-time `WORKSPACE_BOOTSTRAP_TOKEN` is set in the API environment and run:

```powershell
.\scripts\phase6_bootstrap_owner.ps1
```

The script prompts for workspace name, owner username/email/display name, bootstrap token, and owner password. It calls the workspace bootstrap endpoint. After the owner is successfully created:

1. Remove `WORKSPACE_BOOTSTRAP_TOKEN` from `.env`.
2. Restart the API so the bootstrap credential is no longer configured.
3. Sign in with the owner account.
4. Complete authenticator-app TOTP enrollment.
5. Store the one-time recovery codes securely; they are shown only during the setup/rotation flow.

Do not rerun bootstrap after owner setup is complete.

### Invite employees

From the workspace member/admin screen, create invitations and assign the intended role. Employees accept their invitation, set their account credentials, and complete mandatory TOTP enrollment before using the workspace.

Invitation tokens are short-lived and single-use. The initial implementation returns invitation information to the administrator; automated email delivery is not part of the documented first release. Deliver invitation links through an approved secure company channel and do not paste them into public tickets or logs.

### Manage access

- Assign repository permissions to reviewers/viewers based on their work.
- Review role and membership changes in the audit view.
- Deactivate accounts when access is no longer required.
- Revoke sessions when a device or session should no longer be trusted.
- Rotate recovery codes if they are lost or may have been exposed.

---

## 13. GitHub App and pull-request workflow

### GitHub App configuration

The GitHub App must be installed on the repositories to be reviewed. Configure the webhook endpoint as:

```text
https://YOUR_API_HOST/webhooks/github
```

Use the same webhook secret in the GitHub App configuration and API environment. The App permissions required by the implementation include repository metadata/content reads and pull-request read/write access for fetching PR files and posting review comments. Confirm the exact permissions shown in the GitHub App manifest/settings for the deployed version.

### Supported webhook behavior

- `pull_request` actions: `opened`, `synchronize`, and `reopened` trigger the review flow.
- `push` triggers incremental repository indexing.
- Unsupported event/action combinations are ignored.
- Invalid signatures are rejected.
- Duplicate delivery IDs are ignored so retries do not repeat indexing/comment publication.

### Review result

The review service parses the PR diff, uses indexed repository context where available, runs configured checks/review passes, validates findings, and posts accepted findings as GitHub review comments. Supported single-line findings can be emitted using GitHub suggestion formatting.

---

## 14. CI integration

The project includes a reusable composite action at:

```text
.github/actions/ai-code-review/
```

An example workflow is provided at:

```text
.github/workflows/ai-code-review-example.yml
```

The CI workflow sends the repository, pull-request number, and head SHA to the API using a separate `CI_TRIGGER_SECRET` bearer credential. The API checks the submitted repository/PR/SHA against GitHub, verifies the App installation, and reuses the existing review service. Repeated requests for the same repository, PR, and SHA are handled idempotently.

### GitHub repository configuration

Add the `CI_TRIGGER_SECRET` as a GitHub Actions repository secret. Configure `AI_REVIEW_API_URL` as a repository variable containing the API base URL reachable by the GitHub-hosted runner. Do not use `localhost` for a GitHub-hosted runner; it refers to the runner machine, not the developer's PC.

Fork pull requests are rejected by default. Keep that behavior unless a separately reviewed workflow and secret-access design is implemented. Do not switch to `pull_request_target` merely to expose secrets to untrusted fork code.

---

## 15. Benchmarking and evaluation

### Dataset validation

The Phase 4 dataset and schema live in:

```text
datasets/phase4/
```

Benchmark implementation lives in:

```text
benchmarks/
```

### Example development run

```powershell
docker compose exec api python -m benchmarks.runner --split dev
```

Configure candidate model profiles in a local copy of `benchmarks/configs/models.example.json` named `benchmarks/configs/models.json`. Keep API keys in environment variables referenced by the model configuration; do not write secret values into JSON or commit the private config.

Use the development split for iteration. Only run holdout after freezing prompts, model settings, critic configuration, and evaluation rules. The runner requires an explicit `--confirm-holdout` acknowledgement for holdout/all runs; see `documentation/PHASE_4_GUIDE.md` for the complete command sequence.

### How to read the reports

- **Precision:** proportion of predicted findings that strictly match expected findings.
- **Recall:** proportion of expected findings that were found.
- **F1:** harmonic mean of Precision and Recall.
- **File localization:** whether a semantically matched finding points to the expected file.
- **Line localization:** whether the finding is within the configured line tolerance.
- **End-to-end localization:** strict semantic, file, and line match together.
- **Judge score:** secondary explanation-quality score; not a substitute for ground-truth metrics.

The benchmark runner writes run metadata and machine-readable/report outputs. Check each run's dataset checksum, split, prompt version, model identity, and settings before comparing results.

---

## 16. Database and persistence

### Main data groups

- **GitHub/repository data:** repository records, indexed files, AST chunks, symbols, imports, and references.
- **Webhook audit data:** GitHub delivery IDs and processing state for duplicate-delivery protection.
- **Review history:** pull-request review metadata and accepted finding records.
- **Workspace identity:** workspace, users, memberships, invitations, hashed sessions, MFA challenges/recovery codes, and workspace audit events.
- **Access control:** role assignments and per-repository permissions.
- **Chat:** channels, participants, direct conversations, and durable message history.

### Alembic migration chain

The current Phase 5/6 additive migration sequence includes:

| Revision | Purpose |
|---|---|
| `20261207_01` | PR review/finding persistence. |
| `20261207_02` | Workspace identity and memberships. |
| `20261207_03` | Workspace authentication challenges. |
| `20261207_04` | Workspace access control and chat. |

Apply migrations with the command in [Local setup and startup](#11-local-setup-and-startup). Do not manually delete migration rows or drop project tables to resolve an upgrade error; back up and investigate first.

---

## 17. Testing and verification

The repository includes backend tests for:

- Unified diff parsing and changed-line mapping.
- Tree-sitter code intelligence and indexing behavior.
- Phase 3 review rules, structured output, evidence validation, critic behavior, and suggestion formatting.
- Benchmark dataset validation, matching, metrics, provider clients, runner orchestration, judge, audit, and reporting.
- Dashboard APIs and review persistence.
- GitHub OAuth/CI trigger contracts.
- Workspace account security, MFA/session contracts, role/access enforcement, and chat/presence routes.
- Release packaging and secret/path scanning.

### Backend test command

Run from the repository root with the API test environment available:

```powershell
docker compose exec api pytest apps/api/tests -q
```

Alternatively, run the test suite in the project's configured Python environment:

```powershell
python -m pytest apps/api/tests -q
```

### Frontend tests and production build

```powershell
Set-Location .\apps\dashboard
npm ci
npm run test
npm run build
Set-Location ..\..
```

### Compose and release checks

```powershell
docker compose config
python .\scripts\scan_release.py --help
```

Use the exact arguments documented by the release scripts and the phase verification guides. Also perform the browser and GitHub integration checks below; unit tests alone do not prove live GitHub, WebSocket, or browser behavior.

### End-to-end acceptance checklist

- A test pull request triggers one webhook review and comments are attached to the expected changed lines.
- Replayed GitHub deliveries are not processed twice.
- A push indexes changed files and removes deleted files from the index.
- A search returns relevant AST chunks and related cross-file symbols.
- Seeded review fixtures exercise the intended static rules and the evidence/critic controls.
- Dashboard review history and findings reflect persisted review data.
- Development and holdout evaluation views remain separate.
- A same-repository GitHub Actions run triggers and polls a review successfully.
- Workspace owner login requires valid password and TOTP.
- Invitations are one-time, expire, and can be revoked/resubmitted according to the member flow.
- Role and repository grants are enforced by API requests, not only frontend state.
- Viewers can read chat but cannot send messages.
- Private channels and DMs are visible only to their participants.
- Messages remain available after reconnect because history is stored in PostgreSQL.
- Two connected participants receive new messages live.
- Admin presence displays online/offline and last-seen information.
- Private messages are not exposed to administrators merely because of the admin role.
- Existing webhook, indexing, review, benchmark, and CI behavior remains functional after workspace integration.

---

## 18. Operations and backups

### Inspect service state and logs

```powershell
docker compose ps
docker compose logs --tail=200 api
docker compose logs --tail=100 dashboard
docker compose logs --tail=100 postgres
docker compose logs --tail=100 redis
```

### Database backup

A PowerShell helper is included:

```powershell
.\scripts\backup_workspace.ps1
```

Review the script and backup destination before running it. Store backups outside the repository and protect them as confidential company data. Periodically test restoration into a separate database/environment.

### Safe update rules

- Back up the code and PostgreSQL database before applying overlays, migrations, or dependency updates.
- Preserve `.env`, GitHub App private keys, model configurations, and the PostgreSQL named volume.
- Review `git diff` after applying an update.
- Apply Alembic migrations before routing normal traffic to a changed API schema.
- Do not use `docker compose down -v` for routine restart/upgrade operations.

---

## 19. Production and security considerations

The shipped Docker Compose configuration is a local/controlled single-host baseline. Before exposing the application to a wider company network or the public internet:

1. Put the dashboard/API behind a maintained HTTPS reverse proxy or load balancer.
2. Set `ENVIRONMENT=production` and use fresh, high-entropy secrets from a secret manager.
3. Set `DASHBOARD_URL` to the exact public HTTPS origin used by the browser.
4. Ensure `/api/` is proxied correctly and `/ws/` supports WebSocket Upgrade headers.
5. Keep PostgreSQL and Redis private; do not expose their ports to the public internet.
6. Restrict webhook ingress to the intended API endpoint and validate GitHub signatures.
7. Review GitHub App permissions, OAuth configuration, allowlists, CI secret access, and fork policy.
8. Add external rate limiting/WAF controls before scaling beyond a single API process; application-level in-process throttles are not distributed quotas.
9. Monitor API, worker, database, Redis, Nginx, and GitHub integration errors without logging secret values or private source unnecessarily.
10. Back up PostgreSQL regularly and prove that recovery works.
11. Keep base images and Python/npm dependencies patched; review dependency and supply-chain risks.
12. Perform a separate security review before treating the system as a production multi-tenant SaaS service.

The first workspace release targets one private company workspace. Multi-tenant isolation, horizontal scaling, distributed rate limiting, durable background job orchestration, and broader production operations require deliberate additional engineering and review.

---

## 20. Known boundaries and interpretation notes

- The default `hashing` embedding provider creates deterministic vectors by hashing code/query tokens into vector positions. It is a lexical development fallback, **not** a neural semantic embedding model; similar meaning is not inferred in the way a trained embedding model does.
- The optional `openai` embedding provider calls the configured OpenAI embeddings model and requires `OPENAI_API_KEY`. Code/query text sent to that provider leaves the local environment, so enable it only after reviewing the data-handling requirements for the repositories being indexed.
- LLM review is opt-in in the supplied configuration. Enabling it can send repository source context to an external provider.
- The Phase 4 dataset is synthetic and finite; it does not establish performance across every language, framework, repository, or vulnerability class.
- The Phase 4 curated RAG ablation is not a live retrieval-recall benchmark.
- The LLM judge is secondary and must not be reported as ground-truth detection accuracy.
- Presence is based on authenticated connections and heartbeat expiry, not proof of active human attention.
- Workspace invitation email delivery is not included in the documented initial workflow; invitation links must be handled securely by the administrator.
- The CI review task uses FastAPI background processing in the API process in this baseline. A process/container restart can interrupt an in-flight task; a durable queue is a potential future hardening step.
- The first private workspace is not automatically a multi-tenant SaaS deployment.
- Docker Compose and successful local tests do not, by themselves, constitute an independent production security audit.

---

## 21. Detailed project documentation

Phase guides and verification records are kept under `documentation/`. Use the relevant guide when changing a subsystem or diagnosing an issue. The root `README_DEPLOYMENT.md` contains the deployment and operations runbook.

| Document | Contents |
|---|---|
| `README_DEPLOYMENT.md` | Docker deployment, configuration, migrations, GitHub integration, backup, and operations. |
| `documentation/PHASE_2_GUIDE.md` | Tree-sitter indexing, AST chunking, hybrid retrieval, and indexing checks. |
| `documentation/PHASE_3_GUIDE.md` | Static pre-filter, LLM review passes, evidence gate, critic, and review tests. |
| `documentation/PHASE_4_GUIDE.md` | Dataset, benchmark runner, scoring, holdout discipline, judge, and ablations. |
| `documentation/PHASE_4_VERIFICATION.md` | Phase 4 verification checklist and interpretation notes. |
| `documentation/PHASE_5_GUIDE.md` | ReviewOps dashboard, authentication, CI stages, and implementation map. |
| `documentation/PHASE_5_ARCHITECTURE.md` | Phase 5 runtime and authentication architecture. |
| `documentation/PHASE_5_ACTION_GUIDE.md` | Reusable GitHub Action setup and workflow integration. |
| `documentation/PHASE_5_STRUCTURE.md` | Dashboard and API structure reference. |
| `documentation/PHASE_5_VERIFICATION.md` | Phase 5 acceptance and verification notes. |
| `documentation/phase6/PHASE_6_GUIDE.md` | Private workspace objectives, roles, authentication, collaboration, and stage map. |
| `documentation/phase6/PHASE_6_STAGES_1_2_GUIDE.md` | Workspace schema, owner bootstrap, accounts, MFA, invitations, and sessions. |
| `documentation/phase6/PHASE_6_STAGES_3_4_GUIDE.md` | Server-side access control, repository permissions, chat, and presence backend. |
| `documentation/phase6/PHASE_6_STAGES_5_6_GUIDE.md` | Workspace dashboard, integration, readiness, backup, and deployment. |
| `documentation/phase6/PHASE_6_STAGES_1_2_VERIFICATION.md` | Workspace foundation and authentication verification. |
| `documentation/phase6/PHASE_6_STAGES_3_4_VERIFICATION.md` | Access-control, chat, and presence verification. |
| `documentation/phase6/PHASE_6_STAGES_5_6_VERIFICATION.md` | Dashboard integration, deployment, and final hardening verification. |


---

## Project completion summary

The completed project now combines:

- A GitHub App that receives pull-request and push events.
- A repository-aware code intelligence and hybrid retrieval layer.
- A multi-pass review pipeline with deterministic evidence controls and critic filtering.
- A benchmark/evaluation framework for measuring review quality.
- A ReviewOps dashboard with persisted review history and CI integration.
- A private company workspace with secure employee accounts, role/repository access, team chat, and online/offline presence.

**All six phases are implemented.** For ongoing maintenance, use this README as the project overview and the phase-specific guides as the detailed operational and development references.
---

## 22. Recommended future hardening

The six implementation phases are complete for the current private-workspace scope. The following items are future improvements, not claims about features already delivered:

1. **Durable background jobs:** move CI review execution from in-process FastAPI background work to a durable queue/worker so API restarts do not interrupt in-flight reviews.
2. **Production scaling:** add distributed rate limits, multi-instance WebSocket/presence coordination, and an independently managed worker tier before horizontal scaling.
3. **Invitation delivery:** integrate a company-approved email provider for invitation delivery, expiry reminders, and account notifications.
4. **Operational assurance:** add centralized metrics/alerts, tested database restore procedures, dependency scanning in CI, and a separate security assessment before internet-facing production use.
5. **Evaluation expansion:** grow the benchmark with more real-world, permission-cleared repositories, languages, and independently reviewed examples while preserving a held-out test set.
6. **Portfolio presentation:** add real dashboard screenshots or a short demo GIF, a concise architecture diagram, and the final repository/license details once those assets and decisions are ready.

Do not add a license declaration until a license has actually been selected and committed.
