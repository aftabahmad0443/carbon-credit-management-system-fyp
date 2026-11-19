# System Weakness Audit

Evidence-based audit of the AI-Powered Blockchain-Based Carbon Credit Management
System. Every finding below is supported by a file/line reference **and** a test
or command that was actually run. Risks that could not be exercised are marked
**Unverified** and are not presented as bugs.

**Date:** 2026-10-09 · **Backend:** FastAPI · **DB:** SQLite (`DATABASE_BACKEND=sqlite`) · **Models:** 3 real `.pkl` pipelines

## Severity scale

- **P0** — data loss, production exposure, credential leak, destructive DB behaviour, severe authz failure
- **P1** — cannot start, DB unreachable, login broken, AI unavailable, major workflow failing
- **P2** — wrong mapping, broken individual feature, incomplete validation, recoverable sync problem
- **P3** — maintainability, logging, docs, minor performance

## Fix status summary

| ID                       | Severity        | Component            | Fixed?            | Regression test                                                         |
| ------------------------ | --------------- | -------------------- | ----------------- | ----------------------------------------------------------------------- |
| W-1                      | P2              | credits / challenges | **Yes**           | `test_alert_outcome_is_idempotent`                                      |
| W-2                      | P1              | health endpoint      | **Yes**           | `tests/test_health*` (existing) + live run                              |
| W-3                      | P2              | blockchain bridge    | **Yes**           | import + full suite                                                     |
| W-4                      | P2              | credits / challenges | **Yes** (via W-1) | `test_alert_outcome_is_idempotent`                                      |
| W-6                      | P2              | credits API trust    | **Yes (partial)** | `test_apply_outcome_rejects_band_that_disagrees_with_stored_assessment` |
| W-9                      | P2              | credits API          | **Yes**           | `test_cannot_complete_another_users_challenge`                          |
| W-10                     | P2              | test infrastructure  | **Yes**           | full suite now deterministic across runs                                |
| W-5, W-7, W-8, W-11…W-16 | P3 / Unverified | various              | Documented        | —                                                                       |

---

## W-1 · P2 · Alert-band outcome was not idempotent — **FIXED**

- **Component:** `app/services/credit_service.py::apply_risk_outcome`
- **Evidence (before fix):** the duplicate guard queried `credit_transactions`,
  but the `Alert` branch writes only to `challenges`. Reproduction: sign up, POST
  `/credits/apply-outcome {"band":"Alert","risk_score":40}` twice, then read
  `/credits/summary` → **6 challenge rows** for one user (3 expected).
- **Impact:** repeated/concurrent requests inflate a user's challenge list
  without bound; the "official record" of assigned challenges becomes wrong.
- **Root cause:** idempotency was checked against the wrong table for this band.
- **Fix:** the `Alert` branch now checks for existing challenges for the user and
  returns `{"action":"already_applied"}` when any exist.
- **Regression test:** `tests/test_business_rules.py::test_alert_outcome_is_idempotent` (PASS).

## W-2 · P1 · `/health/database` mislabelled the active database — **FIXED**

- **Component:** `app/routes/health.py`
- **Evidence (before fix):** with `DATABASE_BACKEND=sqlite` the probe correctly
  read the SQLite store, but the response hardcoded `"database": "supabase-postgrest"`.
- **Impact:** an operator diagnosing an outage is told the wrong backend; a
  SQLite-only deployment looks like it depends on Supabase.
- **Fix:** the label is derived from `_use_local_db()` → `sqlite-local` or
  `supabase-postgrest`.
- **Regression:** existing health tests + live `GET /health/database` returns `sqlite-local`.

## W-3 · P2 · Duplicate `penalize_critical` definition — **FIXED**

- **Component:** `app/services/blockchain_service.py` (lines 174–177 before fix)
- **Evidence:** two identical `def penalize_critical` in a row; the second
  silently shadows the first.
- **Impact:** maintenance hazard; a future edit to the first would have no effect
  — a classic source of "I fixed it but nothing changed" bugs.
- **Fix:** duplicate removed.

## W-4 · P2 · Challenge creation had no dedup for Alert — **FIXED**

Same root cause as W-1; resolved by the same guard. Challenges are now created
once per user.

## W-6 · P2 · `apply-outcome` trusted the client's band — **FIXED (partial)**

- **Component:** `app/routes/credits.py::apply_outcome`, `credit_service.latest_risk_band`
- **Evidence (before fix):** a brand-new account with **no risk history** could
  POST `{"band":"Excellent","risk_score":0}` and receive **+50 credits and an
  Excellence Certificate** — while the server's own `GET /credits/eligibility`
  reported `eligible: false`. The reward engine never consulted the AI-derived
  state.
- **Impact:** the integrity link between "the model scored you Excellent" and
  "you are paid for being Excellent" did not exist; a client could self-assert
  the best band.
- **Fix:** `apply_outcome` now derives the expected band from the caller's latest
  **stored** risk result (`latest_risk_band`) and refuses a mismatch with
  `409 band_mismatch`. A matching band is still accepted.
- **Residual (documented, intentional):** when the caller has _no_ stored risk
  history, the outcome is still allowed (there is nothing to contradict). This
  preserves the prototype's manual-demo workflow and the existing frontend
  contract check. Closing this fully would require making a stored risk
  assessment mandatory before any outcome — a **product decision**, not a
  unilateral change. Tracked as **W-6b (P3, recommended)**.
- **Regression test:** `test_apply_outcome_rejects_band_that_disagrees_with_stored_assessment` (PASS).

## W-9 · P2 · Challenge completion reported success on a no-op — **FIXED**

- **Component:** `app/routes/credits.py::complete_challenge`
- **Evidence (before fix):** another user calling
  `/credits/challenges/{id}/complete` got **HTTP 200 "Challenge completed"**
  while the row was (correctly) left untouched. Confirmed by probe: owner's
  challenge stayed `open`, response said success.
- **Impact:** a silent no-op reported as success — the UI shows "done", nothing
  changed, and the failure is undiagnosable.
- **Note:** the _security_ property held (the update is scoped by `user_id`); the
  defect was the false success, not a cross-user write.
- **Fix:** the route now returns `404 challenge_not_found` when the scoped update
  matched no row.
- **Regression test:** `test_cannot_complete_another_users_challenge` (PASS).

## W-10 · P2 · Tests were not deterministic — **FIXED**

- **Component:** `backend/tests/conftest.py`
- **Evidence:** running the suite twice produced **different results**
  (`test_critical_burns_credits`, `test_dangerous_grace_not_enforced_before_deadline`
  and the isolation test flipped between pass and fail). Root cause: the fake
  auth store minted **deterministic ids** (`user-1`, `user-2`, …) while the
  throwaway SQLite ledger persists rows **across pytest processes**; a stale
  `credit_transactions` row from a previous run re-attached to a "new" `user-1`.
- **Impact:** flaky tests erode trust in the whole suite; real regressions hide
  behind noise.
- **Fix:** `FakeAuthStore` now carries a per-session `run_id` and ids are
  `user-<run_id>-<n>`, so a stale row can never attach to a new user. One brittle
  assertion that hardcoded `access-user-1` now derives the id from the signup
  response.
- **Verification:** two consecutive full runs → **83 passed** both times.

---

## Findings that are real but were NOT changed (documented)

### W-5 · P3 · Off-chain outcomes can read as "pending on-chain"

`credit_service._chain` returns `tx_hash=None` with an `off-chain: …` note. The
frontend (`CreditsPage.jsx` line 97) renders `c.tx_hash ? … : 'pending on-chain'`,
so a genuinely off-chain certificate can display as "pending". The data is
correct; only the UI wording is misleading. **Recommendation:** surface the
`note` field instead of assuming pending.

### W-7 · P3 · Public `/health/models` exposes internals

Reports estimator class names, artifact file names and feature lists. No secrets,
but more than a public endpoint needs. **Recommendation:** require auth or reduce
to a boolean per model.

### W-8 · Unverified · Supabase/PostgreSQL production path

`backend/.env` points at `lvmvoowsgzevznsuccac.supabase.co`, which no longer
resolves in DNS, and `DATABASE_BACKEND=sqlite` is set. The Supabase code path
(`create_supabase_client`, `attach_session`, `ping`) is therefore **untested in
this environment**. It is not claimed to be broken — it is simply unverified.

### W-11 · P3 · No declared foreign keys

`local_db.init_db()` declares no `FOREIGN KEY` constraints; referential integrity
is maintained only by application code. Observed state is clean (0 orphans — see
`scripts/check_db_relations.py`), but a future bug could insert an orphan. Adding
constraints would require a data migration; **not done** (the brief forbids
unnecessary schema changes). **Recommendation:** add FKs in a reviewed migration.

### W-12 · P3 · Local store has no server-side pagination / efficient filtering

`local_db._Query` loads whole tables and filters in Python; `balance()` reads up
to 10 000 ledger rows per call. `GET /credits/summary` was measured at **1.4 s
cold** (≈40 ms warm). Fine for a prototype; a real deployment needs indexes and
SQL-side filtering.

### W-13 · P3 · No rate limiting

Nothing throttles `/auth/login`, `/emissions/*` or `/chatbot/ask`. A prototype
gap; **recommendation** for any internet-facing deployment.

### W-14 · P3 · No request-correlation id in logs

`RequestLoggingMiddleware` logs method/path but there is no correlation id linking
the rows a single request writes. **Recommendation:** add one to the log context.

### W-15 · Unverified · On-chain behaviour

No Hardhat node was running, so real mint/burn/transfer/marketplace settlement
could not be exercised. The _bridge_ was inspected and its safety properties are
covered by `tests/test_blockchain_safety.py` (no fake hashes, no assumed
confirmations, honest off-chain fallback). **On-chain confirmation remains unverified.**

### W-16 · P3 · Chatbot is keyword-based

`chatbot_service.answer` matches keywords and answers from the caller's own rows.
It never invents data (verified: it honestly reports "no risk score yet"), but it
can misroute an ambiguous question. Documented as a limitation, not a bug.

---

## Audit categories with no confirmed defect

- **Security (G):** no plaintext passwords (PBKDF2-HMAC-SHA256, `local_db._hash_password`);
  no secrets in code or in the reports; owner scoping verified end-to-end
  (`test_owner_isolation_end_to_end`); login required on every private route
  (`test_e1`); wrong tokens rejected (`test_e2`, `test_e3`).
- **AI integration (D):** all three artifacts load, feature order is verified
  against `feature_names_in_`, inference errors surface as `503` rather than fake
  values, NaN guards present. No accuracy claim is made from demo data — the
  reported metrics come from the original training run (`ml_models/metrics.json`).
- **Data quality (A):** generated rows satisfy the schema and the API validators
  (enforced at generation time); 0 orphan rows, 0 duplicate logical records,
  0 malformed JSON (see DB integrity output).

## Not claimed

This audit does **not** claim production readiness, model accuracy, or on-chain
correctness. It claims that the tested paths behave as described, and it names
exactly what was not tested.
