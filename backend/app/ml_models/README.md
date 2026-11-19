# Trained AI model artifacts

This folder holds the **trained** scikit-learn pipelines used by the backend. They
are exported by `ai/training/train_models.py` (the reproducible training entry
point that matches the three notebooks). Nothing here is trained at runtime — the
backend only *loads* these artifacts.

## Actual artifacts present

| File | Model | Format | Library |
|------|-------|--------|---------|
| `xgboost_emission_model.pkl` | 1. Emission Prediction | joblib `Pipeline` (prep + XGBRegressor) | scikit-learn + xgboost |
| `random_forest_emission_model.pkl` | 1. Emission Prediction (same winner saved under both names) | joblib `Pipeline` | scikit-learn |
| `isolation_forest_fraud.pkl` | 2. Fraud / Anomaly Detection | joblib `Pipeline` (prep + IsolationForest) | scikit-learn |
| `fraud_isolation_forest.pkl` | 2. Fraud / Anomaly Detection (duplicate name) | joblib `Pipeline` | scikit-learn |
| `xgboost_risk_model.pkl` | 3. Human Behavior Change & Emission Risk Scoring | joblib `Pipeline` (prep + XGBRegressor) | scikit-learn + xgboost |
| `random_forest_risk_model.pkl` | 3. Risk Scoring (same winner saved under both names) | joblib `Pipeline` | scikit-learn |
| `metrics.json` | Training metrics for the candidates above | JSON | — |

`ai/training/train_models.py` saves the *winning* pipeline under both candidate
filenames, so the `xgboost_*` / `random_forest_*` files can be byte-identical.
That is why `metrics.json` names the selected model explicitly.

## How preprocessing is handled

Every artifact is a fitted `Pipeline` whose first step is its own
`ColumnTransformer`: `OneHotEncoder(handle_unknown="ignore")` for the categorical
columns and `StandardScaler` for the numeric ones. **Inference therefore feeds raw
columns as a `pandas.DataFrame` and the pipeline applies the exact preprocessing
fitted during training** — no scaler or encoder is re-created anywhere in the
backend.

## Where the loader looks

`app/services/ai/model_loader.py` resolves this directory from its own file
location, so it works regardless of the process working directory. Override it
with the `MODEL_DIR` (or `MODELS_DIR`) environment variable when deploying the
artifacts elsewhere.

Missing, empty or corrupt artifacts produce a clear diagnostic instead of a
crash: the matching API returns `503 model_not_loaded` / `503 model_unavailable`,
startup logs the reason, and `GET /health/models` reports per-model status.

## Retraining (only when intended)

```
python ai/datasets/generate_datasets.py     # regenerate the synthetic datasets
python ai/training/train_models.py          # retrain + re-export into this folder
```

**Do not commit large model binaries to a public repo without checking their
size** — consider Git LFS or documenting the download step for teammates.

