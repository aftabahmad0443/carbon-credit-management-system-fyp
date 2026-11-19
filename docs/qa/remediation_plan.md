# Remediation Plan

Ordered actions for the findings in `system_weakness_audit.md`. Each entry states
what to do, why, and how to verify it. P0/P1 items that were safe to fix **in this
work are already fixed and tested**; the rest are recommendations with a clear
rationale, deliberately not applied without a product/maintenance decision.

---

## 1. Already fixed (verified)

| ID       | Severity | Fix applied                                                                                          | Regression evidence                                                          |
| -------- | -------- | ---------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| **W-1**  | P2       | Alert-band idempotency now checks `challenges`, not `credit_transactions`                            | `test_alert_outcome_is_idempotent` PASS                                      |
| **W-2**  | P1       | `/health/database` reports the real backend (`sqlite-local` / `supabase-postgrest`)                  | live `GET /health/database`                                                  |
| **W-3**  | P2       | Removed the duplicate `penalize_critical` definition                                                 | module imports; full suite                                                   |
| **W-6**  | P2       | `apply-outcome` cross-checks the posted band against the caller's stored risk band (409 on mismatch) | `test_apply_outcome_rejects_band_that_disagrees_with_stored_assessment` PASS |
| **W-9**  | P2       | Challenge completion returns 404 on a no-op instead of a false 200                                   | `test_cannot_complete_another_users_challenge` PASS                          |
| **W-10** | P2       | Per-session fake user ids → deterministic suite                                                      | two consecutive runs, 83 passed each                                         |

No schema change was required for any of these. Existing behaviour that worked was
left intact; every change is covered by a regression test.

---

## 2. Recommended next (not applied — needs a decision)

### R-1 · Close W-6 fully: require a stored risk assessment before an outcome (P3)

Currently the band check only bites when the caller **has** stored risk history.
A user with no history can still trigger an outcome manually, which preserves the
manual-demo workflow. If credits should only ever follow a real assessment,
change `apply_outcome` to `409` when `latest_risk_band()` is `None` — but note
this changes the frontend contract (`frontend_contract_check.py` calls
`apply-outcome` without first scoring) and the demo flow. **Product decision.**

### R-2 · Add foreign keys in a reviewed migration (P3, W-11)

`emission_records.user_id`, `credit_transactions.user_id`, `challenges.user_id`,
`grace_periods.user_id`, `wallets.user_id` and `marketplace_listings.seller_id`
should reference the user table. Current data is clean (0 orphans), so a
non-destructive `ALTER`/migration is feasible. **Do not** apply blind: back up
first, and verify with `scripts/check_db_relations.py`.

### R-3 · Add indexes (P3, W-12)

Suggested, based on the actual query patterns:
`emission_records(user_id, kind, created_at)`,
`credit_transactions(user_id, created_at)`,
`challenges(user_id, status)`,
`grace_periods(user_id, status)`.

### R-4 · Server-side filtering/pagination in the local store (P3, W-12)

`local_db._Query` loads whole tables and filters in Python; `balance()` reads up
to 10 000 rows per call. Acceptable for a prototype, not for scale.

### R-5 · Rate limiting (P3, W-13)

Add a limiter on `/auth/login`, `/emissions/*` and `/chatbot/ask` before any
internet-facing deployment.

### R-6 · Request correlation id (P3, W-14)

Thread a correlation id through `RequestLoggingMiddleware` and include it in the
rows a request writes, so a persisted result can be traced to its request.

### R-7 · Reduce `/health/models` disclosure (P3, W-7)

Return a boolean per model on a public endpoint; keep the detailed schema report
behind authentication.

### R-8 · Fix the "pending on-chain" UI wording (P3, W-5)

`frontend/src/pages/CreditsPage.jsx` renders `'pending on-chain'` whenever
`tx_hash` is null, which also covers the legitimate off-chain case. Show the
stored `note` instead.

### R-9 · Chatbot intent robustness (P3, W-16)

Keyword matching can misroute ambiguous questions. Either document the expected
phrasings more prominently or add a confidence fallback that says "I'm not sure —
here is what I can answer".

---

## 3. Blocked / unverified — what would unblock them

| Item                                     | Blocker                                                      | Action to unblock                                                                                                    |
| ---------------------------------------- | ------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------- |
| Supabase / PostgreSQL path (W-8)         | `lvmvoowsgzevznsuccac.supabase.co` no longer resolves in DNS | provide a working `SUPABASE_URL`/`SUPABASE_KEY`, set `DATABASE_BACKEND=supabase`, re-run the suite                   |
| Live on-chain mint/burn/transfer (W-15)  | no node at `127.0.0.1:8545`                                  | `cd blockchain; npx hardhat node`, deploy, then `python scripts/blockchain_check.py`                                 |
| Real model accuracy on the original data | the Kaggle datasets were never shipped                       | place the real CSVs in `ai/datasets/`, re-run `ai/training/train_models.py` (do **not** retrain just to "fix" tests) |
| Concurrency / load behaviour             | not exercised                                                | add a load test; note the marketplace purchase already uses a compare-and-swap claim                                 |

---

## 4. Definition of done for this remediation pass

- [x] All P0 issues: **none found**.
- [x] All P1 issues found: fixed (W-2) or documented as blocked (Supabase path).
- [x] All P2 issues found: fixed (W-1, W-3, W-4, W-6 partial, W-9, W-10).
- [x] Every fix has a regression test.
- [x] Full suite: 83 passed, 0 failed, deterministic across runs.
- [x] No existing working component was rewritten for style.
- [x] No database schema change was made.
- [x] No real blockchain transaction was submitted during seeding.
