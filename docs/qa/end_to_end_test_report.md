# End-to-End Test Report

**Date:** 2026-10-09
**Backend:** FastAPI (`backend/app`) · **DB:** SQLite `backend/local.db` (`DATABASE_BACKEND=sqlite`) · **Frontend:** React + Vite
**Models:** `xgboost_emission_model.pkl`, `isolation_forest_fraud.pkl`, `xgboost_risk_model.pkl`

Every result below was produced by running the command shown. Nothing is
inferred. Items that could not be executed are marked **BLOCKED** or
**UNTESTED**, not passed.

---

## 0. Result summary

| Suite                               | Command                                          | Result                                                                                  |
| ----------------------------------- | ------------------------------------------------ | --------------------------------------------------------------------------------------- |
| Full backend test suite             | `python -m pytest -q`                            | **83 passed, 0 failed, 0 skipped** (24 s)                                               |
| Frontend API contract (live server) | `python scripts/frontend_contract_check.py`      | **28/28 checks passed**                                                                 |
| Extended frontend validation (live) | `python scripts/frontend_validation_extended.py` | **23/23 checks passed**                                                                 |
| Database integrity                  | `python scripts/check_db_relations.py`           | **10/10 checks passed**                                                                 |
| Seed idempotency                    | `python scripts/seed_demo_data.py` ×2            | **0 duplicates on re-run**                                                              |
| Frontend build                      | `npm run build`                                  | **916 modules, built OK**                                                               |
| Browser UI drive                    | browser automation                               | **register → login → dashboard → real prediction; 0 console errors, 0 failed requests** |
| Blockchain (live node)              | `python scripts/blockchain_check.py`             | **BLOCKED** — no node running (safety/fallback tests pass)                              |

Machine-readable pytest results: `docs/qa/pytest_results.xml`.

---

## 1. What was actually run (evidence)

### 1.1 Full suite — 83 tests

```
tests=83 failures=0 errors=0 skipped=0 time=23.960s
```

Breakdown of the new tests added by this work:

| File                              | Tests | Covers                                                                              |
| --------------------------------- | ----- | ----------------------------------------------------------------------------------- |
| `tests/test_end_to_end_flow.py`   | 2     | Phases 7 & 10 of the flow; owner isolation                                          |
| `tests/test_business_rules.py`    | 31    | band boundaries 0/30/31/50/51/70/71/100, reward, grace, penalty, idempotency, authz |
| `tests/test_blockchain_safety.py` | 6     | no fake tx hashes, no assumed confirmations, honest fallback                        |
| (existing suite)                  | 44    | auth, AI models, persistence, workflow                                              |

### 1.2 End-to-end data flow (Phase 7)

Executed through the real HTTP layer with the real models:

```
Demo user -> auth -> emission input -> DB persistence
  -> Model 1 emission prediction  -> result persisted
  -> Model 2 anomaly detection (consumes Model 1 output) -> persisted
  -> Model 3 risk scoring (consumes Model 1 + 2 outputs)  -> persisted
  -> business decision (band) -> reward / challenge / grace / penalty -> DB update
  -> credits summary + chatbot + PDF report
```

Observed values from a real run:

| Stage                         | Observed                                                                  |
| ----------------------------- | ------------------------------------------------------------------------- |
| Emission prediction (Model 1) | `2665.61 tCO2e`, `model_used=xgboost_emission_model.pkl`                  |
| Anomaly detection (Model 2)   | `is_anomaly=True`, `anomaly_score=-0.17383`, `isolation_forest_fraud.pkl` |
| Risk scoring (Model 3)        | `risk_score=40.59`, `band=Alert`, `xgboost_risk_model.pkl`                |
| Persistence                   | `/emissions/latest` returns prediction, fraud and risk rows               |
| Business decision             | Alert → 3 challenges created                                              |
| Report                        | `GET /reports/monthly` → `%PDF`                                           |
| Chatbot                       | answers from the caller's own stored data                                 |

Dependency order follows the models' **real** feature requirements: the fraud
model is fed Model 1's actual output, and the risk model is fed Model 1's and
Model 2's actual outputs. No downstream input is fabricated.

### 1.3 AI models used for real inference

| Model               | Artifact loaded              | Loaded? |
| ------------------- | ---------------------------- | ------- |
| Emission prediction | `xgboost_emission_model.pkl` | yes     |
| Fraud / anomaly     | `isolation_forest_fraud.pkl` | yes     |
| Risk scoring        | `xgboost_risk_model.pkl`     | yes     |

Reported metrics come from the **original training run**
(`backend/app/ml_models/metrics.json`) — not from the demo data:
emission R² 0.9800 / MAE 394.18; anomaly precision 0.5742 / recall 1.0 / F1 0.7295;
risk R² 0.9069 / MAE 4.32. **No accuracy claim is made from synthetic records.**

### 1.4 Business-rule boundaries (Phase 9)

Deterministic tests of the approved bands (these are rule tests, **not** model
predictions):

| Score          | Expected band  | Result |
| -------------- | -------------- | ------ |
| 0, 15, 30      | Excellent      | PASS   |
| 30.01, 31, 50  | Alert          | PASS   |
| 50.01, 51, 70  | Dangerous      | PASS   |
| 70.01, 71, 100 | Critical       | PASS   |
| −1, 101        | clipped safely | PASS   |

Reward/penalty/grace behaviour verified: Excellent → +50 credits + certificate;
Alert → 3 challenges; Dangerous → 45-day grace (not enforced before the
deadline); Critical → −50 credits (burn). Duplicate outcomes are refused.
`apply-outcome` rejects an invalid band or an out-of-range score with 422.

### 1.5 Blockchain (Phase 10)

**BLOCKED for live on-chain execution** — no node was listening at
`http://127.0.0.1:8545`. `scripts/blockchain_check.py` reports
`UNREACHABLE` and refuses to proceed; it also refuses any chain whose id is a
known mainnet.

What _was_ verified (`tests/test_blockchain_safety.py`, 6 tests, all PASS):

- an unknown tx hash is never reported `confirmed`;
- a user with no wallet never receives a tx hash (off-chain note instead);
- `on_chain_balance` is `null` when the chain is unreachable — a number is never
  invented;
- the off-chain ledger still records the reward so the app keeps working;
- wallet addresses are format-validated (`0x…` 40 hex);
- credit issuance requires a wallet even when the AI band is eligible.

**No fake confirmed blockchain records exist in the database.**

### 1.6 Frontend validation (Phase 11)

- `npm run build` — 916 modules, no errors → the existing frontend is not broken.
- Live-server contract check — **28/28** (login, `/auth/me`, predict, fraud, risk,
  latest, credits summary, apply-outcome, error envelope, 401).
- Extended live check — **23/23** (history, models status, eligibility,
  recommendations, market, chatbot, monthly + yearly PDF, invalid-period 400,
  invalid-kind 422, validation 422, unauthenticated 401, cross-user isolation).
- Browser drive — registered, logged in through the real UI, landed on the
  authenticated dashboard, submitted the emission form and saw
  **2665.61** from the real model, with **0 console errors and 0 failed requests**
  (`docs/qa/frontend_emissions.png` shows the auth-guarded route redirecting to
  sign-in, confirming access control).

Latency observed (warm, local):

| Endpoint                          | Time                                |
| --------------------------------- | ----------------------------------- |
| Model inference (`/emissions/*`)  | 35–95 ms                            |
| `/emissions/latest`               | ~10 ms                              |
| `/health/database`                | ~8 ms                               |
| `/credits/summary`                | ~40 ms warm / **1.4 s cold** (W-12) |
| `/reports/monthly` (PDF + charts) | ~330 ms                             |

### 1.7 Seed idempotency (Phases 2–4)

```
run 1: users created: 3, users skipped: 0, rows created: {emission_records: 18, ...}
run 2: users created: 0, users skipped: 3, rows created: {}
```

Demonstrated: `--dry-run` writes nothing; a run without `ALLOW_DEMO_SEED=true`
exits **2** with a refusal message; pre-existing accounts are never modified.

### 1.8 Database integrity

```
PASS  emission record -> owner            (0 orphan rows)
PASS  credit ledger -> owner              (0 orphan rows)
PASS  challenge -> owner                  (0 orphan rows)
PASS  grace period -> owner               (0 orphan rows)
PASS  wallet -> owner                     (0 orphan rows)
PASS  listing -> seller                   (0 orphan rows)
PASS  session -> owner                    (0 orphan rows)
PASS  no duplicate emission_records
PASS  unique user emails
PASS  emission_records JSON parses
10 passed, 0 failed
```

---

## 2. Passed / Failed / Blocked / Untested

| Item                                    | Status                                 |
| --------------------------------------- | -------------------------------------- |
| Backend startup + model warm-up         | **PASS**                               |
| Auth (signup, login, session, me)       | **PASS**                               |
| Authorization + owner scoping           | **PASS**                               |
| Model 1 real inference + persistence    | **PASS**                               |
| Model 2 real inference + persistence    | **PASS**                               |
| Model 3 real inference + persistence    | **PASS**                               |
| Business-rule boundaries + idempotency  | **PASS**                               |
| Challenge / reward / grace / penalty    | **PASS**                               |
| Report generation (monthly, yearly)     | **PASS**                               |
| Chatbot (own data only)                 | **PASS**                               |
| Seed idempotency + DB safety            | **PASS**                               |
| Frontend build + live contract          | **PASS**                               |
| Blockchain fallback / safety properties | **PASS**                               |
| Live on-chain mint/burn/transfer        | **BLOCKED** (no node)                  |
| Supabase / PostgreSQL path              | **UNTESTED** (host no longer resolves) |
| Real Kaggle dataset accuracy            | **UNTESTED** (dataset not shipped)     |
| Concurrency / load                      | **UNTESTED**                           |

---

## 3. Defects found and fixed during this work

| ID   | Severity | What                                        | Fixed         | Verified by                                                             |
| ---- | -------- | ------------------------------------------- | ------------- | ----------------------------------------------------------------------- |
| W-1  | P2       | Alert-band outcome not idempotent           | yes           | `test_alert_outcome_is_idempotent`                                      |
| W-2  | P1       | health endpoint mislabelled the DB          | yes           | live run + tests                                                        |
| W-3  | P2       | duplicate `penalize_critical` def           | yes           | import + suite                                                          |
| W-6  | P2       | client could assert its own risk band       | yes (partial) | `test_apply_outcome_rejects_band_that_disagrees_with_stored_assessment` |
| W-9  | P2       | challenge completion reported false success | yes           | `test_cannot_complete_another_users_challenge`                          |
| W-10 | P2       | non-deterministic test isolation            | yes           | two consecutive full runs both 83-pass                                  |

Full detail: `docs/qa/system_weakness_audit.md`.

---

## 4. Exact reproduction commands

```powershell
# --- backend tests ---------------------------------------------------------
cd backend
python -m pytest -q                       # expect: 83 passed
python -m pytest --junit-xml=..\docs\qa\pytest_results.xml

# --- database integrity ----------------------------------------------------
python scripts/check_db_relations.py      # expect: 10 passed, 0 failed

# --- schema + model contracts ---------------------------------------------
python scripts/seed_demo_data.py --inspect
python scripts/seed_demo_data.py --dry-run --count 10

# --- seed (opt-in, idempotent) --------------------------------------------
$env:ALLOW_DEMO_SEED = 'true'
python scripts/seed_demo_data.py --count 10
python scripts/seed_demo_data.py --count 10      # expect: 0 created, 10 skipped

# --- live-server frontend validation --------------------------------------
python -m uvicorn app.main:app --port 8012       # in one shell
python scripts/frontend_contract_check.py        # in another: 28/28
python scripts/frontend_validation_extended.py   # 23/23

# --- blockchain (opt-in, local only) --------------------------------------
cd ..\blockchain ; npx hardhat node              # separate shell
cd ..\backend ; python scripts/blockchain_check.py

# --- frontend --------------------------------------------------------------
cd ..\frontend
npm install ; npm run build
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8012' ; npm run dev
```

### Environment required

| Variable                                        | Purpose                                           |
| ----------------------------------------------- | ------------------------------------------------- |
| `DATABASE_BACKEND=sqlite`                       | run against the bundled local DB (as `.env` does) |
| `JWT_SECRET`                                    | session signing                                   |
| `ALLOW_DEMO_SEED=true`                          | required only for writing demo data               |
| `BLOCKCHAIN_RPC_URL` + `BLOCKCHAIN_PRIVATE_KEY` | required only for on-chain work                   |
