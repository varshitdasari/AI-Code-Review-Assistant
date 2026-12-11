# AI Code Review Assistant (ReviewOps)

Full-stack AI-powered GitHub Pull Request code review platform and private team workspace built with **FastAPI**, **PostgreSQL (`pgvector` + `tsvector` + RRF hybrid RAG)**, **Redis**, **Tree-sitter AST indexing**, **Gemini API** multi-pass review, and a **React + TypeScript** analytics dashboard with RBAC, 6-digit TOTP MFA, real-time presence, and team chat.

---

## Key Capabilities

* **Automated GitHub PR Code Review:** GitHub App webhook ingestion (HMAC-SHA256 verification, Redis delivery deduplication, line-level diff parsing), Tree-sitter AST hybrid RAG (`pgvector` + `tsvector` + RRF + caller/callee graph), and multi-pass Gemini API review (bugs, security, performance, tests) posting inline Review Comments and GitHub Check Runs.
* **Evaluation Benchmark & CI Quality Gate:** 50-case benchmark harness (precision, recall, F1, latency, tokens) and dedicated CI review endpoint / GitHub Action gate.
* **Analytics Dashboard & Private Company Workspace:** Review metrics, file hotspots, repository health, member roles (Owner, Reviewer, Viewer), single-use invite onboarding, CSRF-protected session cookies, 6-digit TOTP MFA with recovery codes, repository-level access control, WebSocket presence, audit logs, and team chat.

---

## Tech Stack

* **Backend:** Python 3.12, FastAPI, SQLAlchemy, Alembic, Pydantic v2, Uvicorn
* **AI & RAG:** Google Gemini API (`gemini-3.5-flash-lite`), Tree-sitter AST, PostgreSQL (`pgvector` + `tsvector`), Redis 7
* **Frontend:** React 18, TypeScript, Vite, Tailwind CSS
* **Testing & Infra:** Pytest (133 automated tests), Vitest, Docker Compose, Nginx, GitHub Actions

---

## Repository Structure

```text
ai-code-review-assistant/
  apps/api/         # FastAPI backend, Alembic migrations, AST RAG, Gemini review engine, workspace auth & tests
  apps/dashboard/    # React + TypeScript dashboard, workspace RBAC UI, presence & team chat
  benchmarks/       # 50-case evaluation dataset and benchmark runner
  docker-compose.yml # Multi-service orchestration (api, dashboard, postgres, redis)
  .env.example       # Environment configuration template
```

---

## Local Setup

```bash
cp .env.example .env
# Place GitHub App private key at ./secrets/github-app.pem and set API keys in .env
docker compose up -d --build
docker compose exec api alembic upgrade head
```

* **Dashboard:** `http://localhost:3000`
* **API Health & Docs:** `http://localhost:8000/health/ready` and `http://localhost:8000/docs`
* **Run Tests:** `docker compose exec -e PYTHONPATH=/app api pytest`
