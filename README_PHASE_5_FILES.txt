PHASE 5 — FINAL STAGES 1–7 DELIVERY

Authoritative project overview:
  documentation/PHASE_5_GUIDE.md

Deployment guide:
  README_DEPLOYMENT.md

Stage guides:
  PHASE_5_STAGES_1_2_GUIDE.md
  PHASE_5_STAGES_3_4_GUIDE.md
  PHASE_5_STAGES_5_6_GUIDE.md
  PHASE_5_STAGES_7_GUIDE.md

Implemented capabilities:
  Stage 1 - Dashboard frontend foundations.
  Stage 2 - Evaluation validity, trend split, filtering and detail endpoint.
  Stage 3 - Persisted PR review/finding records and analytics APIs.
  Stage 4 - Dashboard on real review/finding/hotspot/repository data.
  Stage 5 - GitHub OAuth, signed sessions and allowlisting.
  Stage 6 - Protected CI trigger/status API and reusable GitHub Action.
  Stage 7 - Docker/health hardening, deployment docs and clean release packaging.

Release safety:
  Run scripts/package_release.py to create a clean archive and scripts/scan_release.py
  to verify it. Never include .env, .git, secrets/, *.pem, models.json, node_modules,
  dist, Python caches/bytecode or live credentials.

Lockfile note:
  Generate apps/dashboard/package-lock.json with scripts/prepare_dashboard_lock.ps1
  on a machine with npm registry access; then commit it. Docker uses npm ci.

Final acceptance:
  Follow documentation/PHASE_5_VERIFICATION.md. Stage 7 code being packaged does not
  imply that Docker builds or real GitHub end-to-end tests have already passed.
