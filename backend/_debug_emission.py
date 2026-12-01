import warnings
warnings.filterwarnings("ignore")
import joblib, pandas as pd, numpy as np

m = joblib.load("app/ml_models/xgboost_emission_model.pkl")
prep = m.named_steps["prep"]
est = m.named_steps["model"]

print("prep transformers:", [(n, t) for n, t, _ in prep.transformers_])
print("output feature names:", prep.get_feature_names_out())

rows = [
    dict(industry_type="manufacturing", organization_size="medium", location="punjab", year=2026,
         fuel_consumption=2400.5, electricity_usage=3200.0, renewable_energy_percentage=22.0,
         production_volume=12000.0, fleet_size=14, machine_hours=3800.0, historical_emissions=4100.0),
    dict(industry_type="agriculture", organization_size="small", location="islamabad", year=2026,
         fuel_consumption=300.0, electricity_usage=450.0, renewable_energy_percentage=78.0,
         production_volume=900.0, fleet_size=2, machine_hours=600.0, historical_emissions=1200.0),
]
df = pd.DataFrame(rows)
X = prep.transform(df)
print("X finite:", np.isfinite(X).all(), "shape", X.shape)
print("X sample:", np.round(X[0][:6], 3))
print("preds:", est.predict(X))
print("num_feature:", est.get_booster().num_features())
