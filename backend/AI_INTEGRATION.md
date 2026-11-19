# AI Model Integration

How the three trained models are wired into the backend. Everything here is a
description of code that exists and has been run; it is not a plan.

## 1. Models discovered

All artifacts live in `backend/app/ml_models/` and were exported by
`ai/training/train_models.py` (the reproducible training entry point whose
feature definitions match the three notebooks).

| #   | Model                                         | Artifact (path relative to `backend/app/ml_models/`)                       | Format            | Framework              |
| --- | --------------------------------------------- | -------------------------------------------------------------------------- | ----------------- | ---------------------- |
| 1   | Emission Prediction                           | `xgboost_emission_model.pkl` (fallback `random_forest_emission_model.pkl`) | joblib `Pipeline` | scikit-learn + xgboost |
| 2   | Fraud / Anomaly Detection                     | `isolation_forest_fraud.pkl` (fallback `fraud_isolation_forest.pkl`)       | joblib `Pipeline` | scikit-learn           |
| 3   | Human Behavior Change & Emission Risk Scoring | `xgboost_risk_model.pkl` (fallback `random_forest_risk_model.pkl`)         | joblib `Pipeline` | scikit-learn + xgboost |

`metrics.json` records the selected candidate and its error metrics for each
model. `ai/training/train_models.py` saves the winning pipeline under **both**
candidate filenames, so e.g. `xgboost_risk_model.pkl` and
`random_forest_risk_model.pkl` may be identical. The loader therefore tries
`xgboost_*` first and reports the file it actually used.

**No `.keras` / `.h5` / `.pt` / `.onnx` artifacts exist in this repository.** The
notebooks referenced LSTM / autoencoder variants, but they were never exported;
only the tabular pipelines above are integrated.

### Input features and outputs

| Model      | Input features (order matters)                                                                                                                                                                                                                                   | Output                                                                             |
| ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| 1 Emission | `industry_type, organization_size, location, year, fuel_consumption, electricity_usage, renewable_energy_percentage, production_volume, fleet_size, machine_hours, historical_emissions`                                                                         | `predicted_emissions` (tCO2e, continuous)                                          |
| 2 Fraud    | `predicted_emissions, reported_emissions, emission_difference, absolute_emission_difference, emission_difference_percentage, carbon_credits_owned, credits_bought, credits_sold, transaction_frequency, credit_activity`                                         | `predict` → `-1` anomaly / `+1` normal; `decision_function` → higher = more normal |
| 3 Risk     | `industry_type, organization_size, location, emission_trend, fuel_consumption, electricity_usage, renewable_energy_percentage, predicted_emissions, fraud_flag, anomaly_score, challenge_completion_rate, behavior_score, penalty_history, carbon_credits_owned` | `risk_score` (0–100 continuous)                                                    |

For Model 2, the API accepts the six raw fields and **derives the four engineered
columns exactly as the training code did** (`ai/services/ai/features.py`):

```
difference = reported - predicted
absolute   = |difference|
percentage = |difference| / clip(predicted, 1e-6, None) * 100
activity   = credits_bought + credits_sold
```

### Preprocessing artifacts reused

None are loaded separately — and that is deliberate. Each `.pkl` is a **fitted
`Pipeline`** whose first step is its own `ColumnTransformer`
(`OneHotEncoder(handle_unknown="ignore")` for categoricals, `StandardScaler` for
numerics). Inference feeds a `pandas.DataFrame` of raw columns and the pipeline
applies the exact scaling/encoding fitted during training. **No scaler or encoder
is re-created anywhere in the backend**, so training and serving cannot drift.

## 2. Code layout

```
backend/app/
├── ml_models/                      # trained .pkl artifacts (unchanged)
├── schemas/emission_schema.py      # request/response models + validation
├── routes/
│   ├── emissions.py                # /emissions/* HTTP layer
│   └── health.py                   # /health/models diagnostics
└── services/
    ├── ml_service.py               # backwards-compatible facade over services/ai
    └── ai/
        ├── model_loader.py         # discovery, verification, caching, diagnostics
        ├── features.py             # shared feature-order + fraud feature engineering
        ├── emission_prediction_service.py
        ├── fraud_detection_service.py
        ├── risk_scoring_service.py
        └── model_manager.py        # orchestration + startup warm-up
```

Database/ORM models were **not touched**: the integration reuses the existing
`emission_records` table (and `credit_transactions`, `challenges`, `grace_periods`
for downstream business logic).

## 3. Lifecycle and configuration

- Models load **once**, during the FastAPI lifespan startup
  (`app/main.py → lifespan → ModelManager.warm_up()`), and are cached in
  `ModelLoader` behind a lock. They are never retrained and never reloaded per
  request.
- A missing/corrupt artifact is logged at startup but **does not stop the app**:
  auth, credits and reports keep working. The failure is reported by
  `GET /health/models` and the affected endpoint returns a precise error.
- Path resolution is independent of the current working directory: the default is
  derived from the source file location (`app/core/config.py`), and `MODEL_DIR` /
  `MODELS_DIR` override it. `ML_MAX_MODEL_MB` caps the artifact size.

### Endpoints

| Method | Path                              | Purpose                                                       |
| ------ | --------------------------------- | ------------------------------------------------------------- |
| POST   | `/emissions/predict`              | Model 1 — emission prediction; persisted as kind `prediction` |
| POST   | `/emissions/fraud-check`          | Model 2 — anomaly detection; persisted as kind `fraud`        |
| POST   | `/emissions/risk-score`           | Model 3 — risk score + band; persisted as kind `risk`         |
| GET    | `/emissions/latest`               | Latest stored result per kind (dashboard cards)               |
| GET    | `/emissions/history?kind=&limit=` | Owner-scoped history                                          |
| GET    | `/emissions/models`               | Authenticated model status                                    |
| GET    | `/health/models`                  | Public model status + failure reason                          |

All `/emissions/*` routes require authentication and are scoped to the caller's
own rows.

## 4. Business rules (not model behaviour)

The band mapping is applied in `risk_scoring_service.py`, never by retraining:

| Score  | Band      | Action layer (see `credit_service.apply_risk_outcome`) |
| ------ | --------- | ------------------------------------------------------ |
| 0–30   | Excellent | Reward credits + Excellence Certificate NFT            |
| 31–50  | Alert     | Create improvement challenges                          |
| 51–70  | Dangerous | 45-day penalty grace period                            |
| 71–100 | Critical  | Immediate penalty (burn credits)                       |

The score is clipped to `[0, 100]` exactly as at training-evaluation time.

## 5. Reviewable / not-yet-integrated

- `anomaly_score` in Model 3's input is the IsolationForest `decision_function`
  value (higher = more normal). That is the real semantics of the trained model;
  it is arbitrary-but-consistent with how the risk model was trained.
- Reporting/chatbot consume the stored `emission_records` unchanged.
- Model 2 is genuinely unsupervised; the API reports an **anomaly** signal and
  never claims proof of fraud.

## 6. Tests

```
cd backend
python -m pytest tests/ -q                    # full suite
python -m pytest tests/test_ai_models.py -q   # AI layer only
python -m uvicorn app.main:app --port 8012    # then, in another shell:
python scripts/frontend_contract_check.py     # live frontend-contract smoke test
```
