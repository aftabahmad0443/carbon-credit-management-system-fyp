import warnings
warnings.filterwarnings("ignore")
import joblib, pandas as pd, numpy as np

pipelines = {
    "emission-xgb": "app/ml_models/xgboost_emission_model.pkl",
    "emission-rf": "app/ml_models/random_forest_emission_model.pkl",
    "risk-xgb": "app/ml_models/xgboost_risk_model.pkl",
    "fraud-if": "app/ml_models/isolation_forest_fraud.pkl",
}
for name, path in pipelines.items():
    p = joblib.load(path)
    out = p.named_steps["prep"].get_feature_names_out()
    est = p.named_steps["model"]
    print(f"{name}: {p.named_steps['prep'].transformers_}")
    print("   feats:", list(out)[:0] or len(out), "| est:", type(est).__name__,
          "| n_features_in_:", getattr(est, "n_features_in_", "n/a"),
          "| num_feature:", est.get_booster().num_features() if hasattr(est, "get_booster") else "n/a")
    print("   transformer order:", [(t[0], list(t[2])) for t in p.named_steps["prep"].transformers_])

em = joblib.load("app/ml_models/xgboost_emission_model.pkl")
print("\nEMISSION output names:")
for i, n in enumerate(em.named_steps["prep"].get_feature_names_out()):
    print(f"  [{i:2d}] {n}")

df = pd.DataFrame([dict(industry_type="manufacturing", organization_size="medium", location="punjab", year=2026,
     fuel_consumption=2400.5, electricity_usage=3200.0, renewable_energy_percentage=22.0,
     production_volume=12000.0, fleet_size=14, machine_hours=3800.0, historical_emissions=4100.0)])
print("\nRAW values:", df.iloc[0].to_dict())
X = em.named_steps["prep"].transform(df)[0]
for i, n in enumerate(em.named_steps["prep"].get_feature_names_out()):
    print(f"  [{i:2d}] {n:38s} {X[i]:12.4f}")
