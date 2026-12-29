import sys
sys.path.insert(0, ".")
import joblib
import pandas as pd
from test_demo_personas import demo_personas
from backend.predictor import _risk_level

pipe_base = joblib.load("artifacts/2b2147fd4057/churn_pipeline.joblib")
pipe_cand = joblib.load("artifacts/candidate_xgb_tuned/churn_pipeline.joblib")

print(f"{'Persona ID':<15} | {'Expected':<10} | {'Baseline P (Risk)':<22} | {'Candidate P (Risk)':<22}")
print("-" * 75)
for p in demo_personas:
    df_row = pd.DataFrame([p])
    pb = pipe_base.predict_proba(df_row)[0, 1]
    pc = pipe_cand.predict_proba(df_row)[0, 1]
    expected = p["user_id"].split("-")[1]
    print(f"{p['user_id']:<15} | {expected:<10} | P={pb:.4f} ({_risk_level(pb):<9}) | P={pc:.4f} ({_risk_level(pc):<9})")
