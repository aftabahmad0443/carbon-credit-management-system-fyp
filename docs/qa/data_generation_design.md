# Data Generation Design

How the demo-data engine works, why it is safe, and how to change what it produces.
Implements Phases 2–6 of the QA brief.

---

## 1. Principles

The generator is **schema-aware** and **model-aware**. It does not hardcode a
fixed CSV of demo rows. Four sources of truth drive it:

| Source                    | What it supplies                                       | Where it is read from                                                                                                |
| ------------------------- | ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------- |
| **A. Database schema**    | table/column names, required vs optional, JSON columns | `scripts/seed/schema.py` → `inspect()` reads the live DB (`PRAGMA table_info` for SQLite, a probe row for PostgREST) |
| **B. Backend validation** | categorical vocabularies, numeric bounds, types        | `app/schemas/emission_schema.py` (the exact validators the API enforces)                                             |
| **C. Trained models**     | feature names, order, categoricals, training ranges    | `app/services/ai/model_loader.py` specs + `ai/datasets/*.csv` statistics                                             |
| **D. Business rules**     | band boundaries, reward/penalty amounts                | `config/demo_data.yaml` + `app/services/credit_service.py`                                                           |

A generated payload is only used if it **passes the API's own Pydantic schema**
(`EmissionPredictionRequest`, `FraudCheckRequest`, `RiskScoreRequest`). If it does
not, generation fails loudly rather than writing an invalid row.

### Adaptation rule

If the schema or a model's feature contract changes, the generator adapts
automatically where it can:

- a **new/renamed column** is picked up by `inspect()`; rows are coerced to the
  real columns (`SeedEngine._coerce_row`) and a missing _required_ column raises
  a clear `SeedSafetyError` instead of producing a broken insert;
- a **changed model feature set** is picked up from the artifact's own
  `feature_names_in_` (the loader already verifies this at load time);
- a **missing trained artifact** is reported (`artifact_present = False`) rather
  than papered over.

It reports what it found with `python scripts/seed_demo_data.py --inspect`.

---

## 2. Configuration

`config/demo_data.yaml` is the single source of tunables. Nothing is scattered in
code. Every value can also be overridden on the command line.

| Key                             | Meaning                                 | Default                   |
| ------------------------------- | --------------------------------------- | ------------------------- |
| `random_seed`                   | reproducibility                         | `20261009`                |
| `users`                         | number of demo organizations            | 6                         |
| `emission_records_per_user`     | activity submissions per user           | 4                         |
| `history_days`                  | chronological window ending today       | 120                       |
| `scenarios`                     | relative scenario weights               | see file                  |
| `optional_field_frequency`      | how often optional fields are populated | 0.7                       |
| `data_variation`                | noise as a fraction of the training std | 0.35                      |
| `include_edge_cases`            | add valid domain-boundary fixtures      | true                      |
| `blockchain_enabled`            | record demo wallets (never sends txs)   | false                     |
| `organization_profiles`         | industry/size/location mix              | 6 profiles                |
| `demo_email_prefix` / `_domain` | stable demo identifiers                 | `demo.qa` / `example.com` |
| `allow_cleanup`                 | enable the opt-in cleanup command       | false                     |
| `band_boundaries`               | approved band edges for rule tests      | 0,30,31,50,51,70,71,100   |

---

## 3. Scenarios (Phase 5)

Generated per organization, weighted by the config. All are _internally
consistent_ and chronologically ordered (oldest → today).

| Scenario        | What it represents                                                                           | Purpose                                             |
| --------------- | -------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| `normal`        | steady, plausible activity                                                                   | normal submission, prediction, history              |
| `improving`     | decreasing emissions / better efficiency (with noise, not forced monotonicity)               | trend analysis, recommendations, behaviour features |
| `increasing`    | rising activity and emissions                                                                | prediction history, risk scoring, challenges        |
| `anomalous`     | large reported-vs-predicted gap + bursty credit activity                                     | anomaly detection, score interpretation             |
| `unusual_valid` | valid values at the edges of the documented domain (zero energy, 100% renewable, max ranges) | numerical stability, extrapolation check            |
| `incomplete`    | optional fields omitted, thin history                                                        | validation, graceful "no history" handling          |

**`anomalous` is never labelled fraud.** The Isolation Forest output is an
_anomaly signal_; the generator stores exactly what the model returns.

---

## 4. Model-aware generation (Phase 6)

Each model is fed **its own real feature contract**, in its own order.

- **Model 1 — Emission prediction.** Categoricals from the organization profile
  (validated against the API vocabulary); numerics drawn around the training
  mean/std read from `ai/datasets/emission_dataset.csv`, scaled by organization
  size and the scenario trend. The payload is validated with
  `EmissionPredictionRequest`, then the **real artifact** produces
  `predicted_emissions`.
- **Model 2 — Anomaly detection.** `predicted_emissions` comes from Model 1's
  real output (never a fabricated number). `reported_emissions` and the credit
  fields are derived from the scenario. The four engineered columns are produced
  by the same code the API uses (`derive_fraud_features`).
- **Model 3 — Risk scoring.** `predicted_emissions`, `fraud_flag` and
  `anomaly_score` come from Models 1 and 2. Behaviour/penalty values come from
  the organization's own history, not invented fraud signals.

Every stored `result` is the verbatim output of the real model — verified by
checking `model_used` on the stored rows (e.g. `xgboost_emission_model.pkl`).

### Business-rule unit tests vs real inference

Two different things, deliberately kept apart:

1. **Real inference** — the seed engine and `tests/test_ai_models.py` /
   `tests/test_end_to_end_flow.py` call the actual artifacts.
2. **Deterministic rule tests** — `tests/test_business_rules.py` feeds known
   scores directly to the banding/decision layer. These are _not_ AI
   predictions and are never described as such.

---

## 5. Idempotency

- Demo emails are **stable** (`demo.qa00@example.com`, …) — never random.
- Each run records the created user ids in `backend/scripts/seed_manifest.json`
  (`demo_user_ids`, `seed`, `created_rows`, `last_run`).
- On re-run, a user is skipped when it exists **and** is listed in the manifest.

Verified: running the command twice reports `users created: 0, users skipped: 3,
rows created: {}` and leaves the row counts unchanged.

---

## 6. Safety (Phase 4)

| Guard                    | Behaviour                                                                             |
| ------------------------ | ------------------------------------------------------------------------------------- |
| Environment opt-in       | refuses unless `ALLOW_DEMO_SEED=true` (exit code 2)                                   |
| Production detection     | refuses when `APP_ENV`/`ENVIRONMENT` is prod/live                                     |
| Supabase guard           | refuses a Supabase URL that is not clearly test/staging                               |
| Never drops/truncates    | only INSERTs; no DDL is executed by the generator                                     |
| Never touches real users | only reuses an account present in the manifest; otherwise aborts with a clear message |
| No fake FKs              | relationships are created in dependency order (user → records → credits)              |
| No fake model output     | every `result` is real inference                                                      |
| No on-chain writes       | the generator sends **no** transactions; blockchain work is a separate, opt-in step   |
| Secrets                  | `--inspect`/reports never print passwords, keys or tokens                             |

### Cleanup

`allow_cleanup: true` + `--cleanup` removes only rows for users in the manifest.
The bundled SQLite PostgREST stand-in implements no `delete()`, so cleanup
**reports `supported: false`** rather than pretending to delete. On Supabase
(real PostgREST) it issues scoped deletes. This is intentional: a demo cleanup
must never fake a destructive operation.

---

## 7. Commands

Run from `backend/`:

```powershell
# 1. Inspect the live schema, model contracts and vocabularies (no writes)
python scripts/seed_demo_data.py --inspect

# 2. Plan only — performs no writes at all
python scripts/seed_demo_data.py --dry-run --count 10

# 3. Create data (requires the explicit opt-in)
$env:ALLOW_DEMO_SEED = 'true'
python scripts/seed_demo_data.py --count 10

# 4. Focused scenario, reproducible seed
python scripts/seed_demo_data.py --scenario anomalous --count 3 --seed 7

# 5. Machine-readable summary
python scripts/seed_demo_data.py --count 5 --json

# 6. Verify relationships and uniqueness afterwards
python scripts/check_db_relations.py
```

Scale and mix are controlled by configuration, not code.

---

## 8. Files added

| File                                    | Role                                      |
| --------------------------------------- | ----------------------------------------- |
| `config/demo_data.yaml`                 | the tunable profile                       |
| `backend/scripts/seed_demo_data.py`     | CLI entry point                           |
| `backend/scripts/seed/schema.py`        | Source A — schema introspection           |
| `backend/scripts/seed/contracts.py`     | Source C — model feature contracts        |
| `backend/scripts/seed/config.py`        | config loading + CLI overrides            |
| `backend/scripts/seed/profiles.py`      | scenario + feature generation             |
| `backend/scripts/seed/generator.py`     | engine, safety, idempotency, manifest     |
| `backend/scripts/seed_manifest.json`    | created at run time (ids of demo records) |
| `backend/scripts/check_db_relations.py` | read-only integrity checker               |
