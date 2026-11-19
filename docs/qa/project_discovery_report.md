# Project Discovery Report

**Project:** AI-Powered Blockchain-Based Carbon Credit Management System (FYP)
**Date:** 2026-10-09
**Method:** source inspection + live in-process execution against the real
configured database. No schema was changed. No existing user records were
touched. Every claim below is either backed by a file path / line reference or by
a command that was actually run (see _Evidence_ clauses).

---

## 0. Executive summary

The system is **substantially more complete than the repository README claims**.
The README marks emissions, AI, credits, blockchain, reports and the chatbot as
"deliberately deferred", but all of those modules exist as working code, and a
full end-to-end flow (signup → predict → fraud → risk → reward/challenge →
summary → chatbot → PDF report) **executes successfully against real trained
models**.

- Backend framework: **FastAPI** (`backend/app/main.py`).
- Database: **SQLite** through a local PostgREST-compatible stand-in
  (`backend/app/services/local_db.py`), selected by `DATABASE_BACKEND=sqlite` in
  `backend/.env`. The original **Supabase/PostgreSQL** path remains intact and is
  used when `DATABASE_BACKEND` is not `sqlite`.
- Frontend: **React + Vite** (`frontend/`), with a MUI-based credits page and
  plain-CSS emissions/dashboard pages.
- AI: **three real trained scikit-learn `Pipeline` artifacts** in
  `backend/app/ml_models/` (emission, anomaly, risk), loaded once at startup.
- Blockchain: a Solidity project in `blockchain/` plus a Web3 bridge
  (`backend/app/services/blockchain_service.py`) targeting a **local Hardhat
  chain** only.

### What works (verified by execution)

| Area                              | Status                             | Evidence                                                                                      |
| --------------------------------- | ---------------------------------- | --------------------------------------------------------------------------------------------- |
| Backend starts, models warm up    | **Works**                          | `_qa_e2e_probe.py` log: `AI model readiness: {'emission': True, 'fraud': True, 'risk': True}` |
| Auth (signup/login/session/me)    | **Works**                          | `POST /auth/signup -> 200`, `GET /auth/me -> 200`                                             |
| Authorization / owner scoping     | **Works**                          | a second user's `/emissions/latest` returns `risk: null`                                      |
| Emission prediction (Model 1)     | **Works**                          | real value `2665.6125 tCO2e`, `model_used=xgboost_emission_model.pkl`                         |
| Fraud/anomaly detection (Model 2) | **Works**                          | `anomaly=True score=-0.17383`, `isolation_forest_fraud.pkl`                                   |
| Risk scoring (Model 3)            | **Works**                          | `Risk score 40.59 -> Alert`, `xgboost_risk_model.pkl`                                         |
| Result persistence + retrieval    | **Works**                          | `/emissions/latest` returns prediction/fraud/risk rows                                        |
| Credit ledger + summary           | **Works**                          | `GET /credits/summary -> 200`                                                                 |
| Report PDF                        | **Works**                          | `GET /reports/monthly -> 200` (application/pdf)                                               |
| Chatbot (own data only)           | **Works**                          | `POST /chatbot/ask -> 200`                                                                    |
| Existing automated tests          | **44 passed, 0 failed, 0 skipped** | `python -m pytest -q`                                                                         |

### What is broken or weak (verified)

| #   | Severity   | Finding                                                                                                                                                                                                                                                                                                                         |
| --- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| W-1 | P2         | **Alert-band outcome is not idempotent.** `apply_risk_outcome` writes _only_ to `challenges` for the `Alert` band, but its duplicate guard reads `credit_transactions`. Re-posting the same Alert band creates a second identical set of 3 challenges. **Reproduced:** 6 challenge rows for one user after two identical calls. |
| W-2 | P1         | **`GET /health/database` reports `database: "supabase-postgrest"` even when the active store is SQLite.** Misleading operator signal (the probe itself correctly probes SQLite).                                                                                                                                                |
| W-3 | P2         | **Duplicate function definition** `penalize_critical` in `backend/app/services/blockchain_service.py` (lines 174–177). The second silently shadows the first. Harmless today (identical bodies) but a maintenance/rot hazard.                                                                                                   |
| W-4 | P2         | **Personalised challenges are created outside a transaction and are never deduplicated by design.** Combined with W-1 this can inflate the challenge list without bound.                                                                                                                                                        |
| W-5 | P3         | `_chain` returns an _off-chain_ note when the blockchain is unreachable, and `credit_service` records the ledger row anyway with `tx_hash = None`. Correct behaviour, but the frontend `CreditsPage` renders `tx_hash ? ... : 'pending on-chain'`, so an off-chain reward can read as "pending" rather than "off-chain".        |
| W-6 | P2         | **`/credits/apply-outcome` is caller-driven** (the client sends `band` + `risk_score`). The backend trusts those values; it does not re-derive the band from the stored risk row. A client could post `Excellent` with any score and receive reward credits + certificate.                                                      |
| W-7 | P3         | `GET /health/models` (public) exposes estimator class names, artifact file names and feature lists. No secrets, but more internal detail than a public endpoint normally needs.                                                                                                                                                 |
| W-8 | Unverified | Could not verify: Supabase/Postgres production path (DNS no longer resolves), external blockchain confirmation, real-marketplace settlement. See _Blocked_.                                                                                                                                                                     |

Full detail, reproduction steps and remediation in `system_weakness_audit.md`.

---

## 1. Frontend (Source of truth: `frontend/src`)

- Framework: React 18 + Vite. Entry `frontend/src/main.jsx`, routing in
  `frontend/src/App.jsx`, auth state in `frontend/src/context/AuthContext.jsx`.
- Pages: Login, Register, Dashboard, Profile, **EmissionsPage**, **CreditsPage**,
  **ReportsPage**, **ChatbotPage**.
- Single API client `frontend/src/services/api.js` — the browser never talks to
  the database directly. Token stored in `localStorage` under
  `carbon_session_token`; requests also send cookies (`credentials: 'include'`).
- Response shapes consumed: `{success, data}` envelope; errors read from
  `payload.error.{code,message}`.
- **Frontend contract mismatch risk:** `EmissionsPage` renders
  `result.predicted_emissions.toFixed(2)` and `result.risk_score.toFixed(1)`;
  both are guaranteed numeric by the backend schemas.

## 2. Backend (Source of truth: `backend/app`)

- Framework: FastAPI (`backend/app/main.py`). Routers: health, auth, users,
  emissions, credits, reports, chatbot.
- Middleware: CORS, `CookieCsrfMiddleware`, `RequestLoggingMiddleware`.
- Uniform envelopes: `ok()` in `app/core/responses.py`; error handlers in
  `app/core/errors.py`.
- Configuration from environment: `app/core/config.py` (`Settings.from_env`).
- Auth: `app/dependencies.py::get_current_user` — verifies a locally-signed
  session token, then re-validates the embedded Supabase token upstream.
  `require_role()` exists as an authorization hook.

## 3. Database

- Declared backend: `DATABASE_BACKEND=sqlite` → `backend/local.db`.
- Actual tables (created by `app/services/local_db.py::init_db`):

| Table                  | Key              | Notes                                                              |
| ---------------------- | ---------------- | ------------------------------------------------------------------ |
| `auth_users`           | `id` (uuid text) | `email` unique; password **PBKDF2-HMAC-SHA256 hashed**             |
| `sessions`             | `access_token`   | `refresh_token` unique, `revoked` flag                             |
| `emission_records`     | `id`             | `user_id`, `kind` ∈ {prediction,fraud,risk}, `input`/`result` JSON |
| `credit_transactions`  | `id`             | `tx_type`, `amount`, `band`, `tx_hash`, `tx_status`, `note`        |
| `wallets`              | `user_id`        | keyed by user, no surrogate `id`                                   |
| `grace_periods`        | `id`             | `penalty`, `deadline`, `status`                                    |
| `challenges`           | `id`             | `title`, `description`, `status`                                   |
| `marketplace_listings` | `id`             | `seller_id`, `amount`, `price_per_credit`, `status`, `tx_hash`     |

- Row counts observed: `auth_users 14`, `emission_records 20`,
  `credit_transactions 7`, `wallets 2`, `marketplace_listings 1`,
  `challenges 0`, `grace_periods 0`, `sessions 16`.
- **No foreign keys are declared** (SQLite stand-in); relationships are enforced
  by application code only. See `system_weakness_audit.md` (DB section).

## 4. AI models (Source of truth: `backend/app/ml_models` + `ai/`)

Artifacts present and loadable:

| #   | Model               | File used                    | Estimator                  | Features |
| --- | ------------------- | ---------------------------- | -------------------------- | -------- |
| 1   | Emission prediction | `xgboost_emission_model.pkl` | Pipeline (XGBRegressor)    | 11       |
| 2   | Fraud / anomaly     | `isolation_forest_fraud.pkl` | Pipeline (IsolationForest) | 10       |
| 3   | Risk scoring        | `xgboost_risk_model.pkl`     | Pipeline (XGBRegressor)    | 14       |

Feature contracts are pinned in `app/services/ai/model_loader.py` (`*_SPEC`) and
verified against the artifact's own `feature_names_in_` at load time. Model 2 is
**unsupervised** and its output is an anomaly signal, not a fraud probability —
the code is explicit about this (`fraud_detection_service.py`).

Reported evaluation metrics (`backend/app/ml_models/metrics.json`, from the
original training run — **not** synthetic demo data):

- Emission: R² 0.9800, MAE 394.18, RMSE 631.08
- Fraud: precision 0.5742, recall 1.0, F1 0.7295 (on injected outliers)
- Risk: R² 0.9069, MAE 4.32, RMSE 5.65

## 5. Business rules (Source of truth: `credit_service.py`, `risk_scoring_service.py`)

- Bands: `0–30 Excellent`, `31–50 Alert`, `51–70 Dangerous`, `71–100 Critical`
  (`band_for_score`, verified by boundary tests).
- Excellent → reward 50 credits + certificate; Alert → 3 challenges;
  Dangerous → 45-day grace, penalty 25; Critical → immediate burn of 50.
- Eligibility gate: only `Excellent` is issuable; an open fraud anomaly blocks
  issuance (`credit_service.eligibility`, `issue_credits`).

## 6. Blockchain

- Solidity contracts in `blockchain/contracts/`. ABIs + addresses exported to
  `backend/app/blockchain_artifacts/`.
- Bridge: `app/services/blockchain_service.py`. Targets
  `BLOCKCHAIN_RPC_URL=http://127.0.0.1:8545` (local Hardhat) with the publicly
  known Hardhat dev keys. Correctly refuses to pretend: `tx_status()` reads the
  real receipt and returns `pending`/`confirmed`/`failed`.
- Ordinary seed generation must **not** submit transactions (honoured by the new
  generator; blockchain is opt-in).

## 7. Tests and tooling that already exist

- `backend/tests/` — pytest suite (auth + AI + persistence + workflow).
  **44 passed.**
- `backend/scripts/frontend_contract_check.py` — live-server contract smoke test.
- `backend/tests/conftest.py` — in-memory Supabase fake + throwaway SQLite file.
- `ai/datasets/generate_datasets.py` — deterministic dataset generator (seed 42)
  that documents the exact feature vocabularies and numerical ranges.
- `ai/training/train_models.py` — reproducible training entry point.

## 8. Missing / not present (things the prompt asked about)

- No ORM models and no migrations (raw SQL DDL inside `local_db.init_db`).
- No Pydantic schema for credits/reports/chatbot requests beyond inline models.
- No rate limiting.
- No structured request-correlation ID in logs (only a request logger).
- No seed/idempotency tooling (this work adds it).

## 9. Blocked / could not verify

| Item                         | Why blocked                                                    | What was done instead                                                                                          |
| ---------------------------- | -------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Supabase/PostgreSQL path     | `lvmvoowsgzevznsuccac.supabase.co` no longer resolves in DNS   | Verified the SQLite path that `.env` actually selects; documented that the Supabase code path is untested here |
| Live blockchain confirmation | No Hardhat node running at `127.0.0.1:8545` at inspection time | Bridge inspected statically; blockchain tests are opt-in and skip cleanly when the node is absent              |
| Real Kaggle datasets         | Repo ships the deterministic generator, not the originals      | Derived vocabularies/ranges from `generate_datasets.py`                                                        |

## 10. Priority of what to test next

1. Seed-data idempotency and DB safety (Phase 2–4).
2. Business-rule boundary tests at 0/30/31/50/51/70/71/100 (Phase 9).
3. The Alert-idempotency defect (W-1) and the caller-supplied-band trust issue
   (W-6) — these are the material correctness defects found so far.
4. Blockchain against a local node, opt-in (Phase 10).
5. Frontend contract against a live server (Phase 11).
