import warnings
warnings.filterwarnings("ignore")
import joblib, pandas as pd

m = joblib.load("app/ml_models/xgboost_emission_model.pkl")
prep = m.named_steps["prep"]
print("OHE categories:", [list(c) for c in prep.named_transformers_["cat"].categories_])
print("scaler mean:", prep.named_transformers_["num"].mean_)

base = dict(industry_type="manufacturing", organization_size="medium", location="punjab", year=2026,
            fuel_consumption=2400.5, electricity_usage=3200.0, renewable_energy_percentage=22.0,
            production_volume=12000.0, fleet_size=14, machine_hours=3800.0, historical_emissions=4100.0)
for loc in ["punjab", "Punjab", "PUNJAB"]:
    for ind in ["manufacturing", "Manufacturing"]:
        r = dict(base, location=loc, industry_type=ind)
        print(f"{loc:10s} {ind:15s} -> {m.predict(pd.DataFrame([r]))[0]:12.2f}")

# sanity: what does the model predict for the dataset's own rows?
df = pd.read_csv("../ai/datasets/emission_dataset.csv").head(5)
print(df[["industry_type", "location", "emissions"]])
print("predictions on real rows:", m.predict(df.drop(columns=["emissions"])).round(2))
print("actual emissions:        ", df["emissions"].round(2).tolist())
