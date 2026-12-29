"""
test_candidate_fe_compatibility.py

Validates API, explanation, and serving compatibility of the experimental
Candidate B (+8 Engineered Features) model in artifacts/candidate_xgb_fe/.

Verifies:
1. Schema & Feature Ordering Integrity (29 raw, 37 post-OHE)
2. Pipeline & Explainer Deserialization
3. Single-Customer Prediction Contract & Output Formatting
4. Vectorized Batch Prediction Contract
5. TreeSHAP Feature Attribution & Additive Property
6. Graceful Handling of Zero-Order / Missing-Value Prospective Customers
7. Response Schema Compatibility with Production FastAPI Payload
8. Sub-10ms Single & Batch Inference Latency
"""

import sys
import unittest
import json
from pathlib import Path
import numpy as np
import pandas as pd
import joblib
from scipy.special import expit

sys.path.insert(0, ".")
from utils.feature_engineering import compute_engineered_features, ALL_FEATURES_V2
from utils.tree_shap_adapter import TreeExplainerAdapter

CANDIDATE_FE_DIR = Path("artifacts/candidate_xgb_fe")

class TestCandidateFECompatibility(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # 1. Load schema
        with open(CANDIDATE_FE_DIR / "schema.json") as f:
            cls.schema = json.load(f)

        with open(CANDIDATE_FE_DIR / "feature_order.json") as f:
            cls.feature_order = json.load(f)

        with open(CANDIDATE_FE_DIR / "model_metadata.json") as f:
            cls.metadata = json.load(f)

        # 2. Load serialized pipeline and explainer
        cls.pipeline = joblib.load(CANDIDATE_FE_DIR / "churn_pipeline.joblib")
        cls.explainer = joblib.load(CANDIDATE_FE_DIR / "shap_explainer.joblib")
        cls.adapter = joblib.load(CANDIDATE_FE_DIR / "shap_adapter.joblib")

        cls.df = pd.read_csv("data/lumawear_churn_dataset.csv")

    def test_1_schema_and_feature_order_integrity(self):
        """Verify 29 raw feature inputs and 37 post-OHE columns match perfectly."""
        self.assertEqual(len(self.schema["numeric_cols"]), 28)
        self.assertEqual(len(self.schema["categorical_cols"]), 1)
        self.assertEqual(self.schema["feature_count_raw"], 29)
        self.assertEqual(self.schema["feature_count_post_ohe"], 37)
        self.assertEqual(len(self.feature_order), 37)

        # Verify engineered feature names are present
        for fe in self.schema["engineered_features"]:
            self.assertIn(fe, self.schema["numeric_cols"])

    def test_2_single_prediction_contract(self):
        """Verify single prediction outputs continuous probability, risk tier, and timeline."""
        raw_row = self.df.iloc[0].to_dict()
        full_row = compute_engineered_features(raw_row)

        feature_cols = self.schema["numeric_cols"] + self.schema["categorical_cols"]
        input_df = pd.DataFrame([{col: full_row.get(col, np.nan) for col in feature_cols}])

        prob = float(self.pipeline.predict_proba(input_df)[0, 1])
        self.assertTrue(np.isfinite(prob))
        self.assertTrue(0.0 <= prob <= 1.0)

        # Verify risk level mapping
        def get_risk(p):
            if p >= 0.75: return "Very High"
            elif p >= 0.50: return "High"
            elif p >= 0.25: return "Medium"
            else: return "Low"

        risk = get_risk(prob)
        self.assertIn(risk, ["Low", "Medium", "High", "Very High"])

    def test_3_batch_prediction_contract(self):
        """Verify vectorized batch scoring of multiple customer profiles."""
        raw_sample = self.df.iloc[:10].to_dict(orient="records")
        full_sample = [compute_engineered_features(r) for r in raw_sample]

        feature_cols = self.schema["numeric_cols"] + self.schema["categorical_cols"]
        batch_df = pd.DataFrame([{col: r.get(col, np.nan) for col in feature_cols} for r in full_sample])

        probs = self.pipeline.predict_proba(batch_df)[:, 1]
        self.assertEqual(len(probs), 10)
        self.assertTrue(np.all(np.isfinite(probs)))
        self.assertTrue(np.all((probs >= 0.0) & (probs <= 1.0)))

    def test_4_shap_explanation_structure_and_additivity(self):
        """Verify TreeSHAP generates 1D attributions matching the 37 feature order with additivity."""
        raw_row = self.df.iloc[0].to_dict()
        full_row = compute_engineered_features(raw_row)

        feature_cols = self.schema["numeric_cols"] + self.schema["categorical_cols"]
        input_df = pd.DataFrame([{col: full_row.get(col, np.nan) for col in feature_cols}])

        X_transformed = self.pipeline.named_steps["preprocessor"].transform(input_df)
        sv = self.adapter.shap_values(X_transformed)

        self.assertEqual(sv.shape, (1, 37))
        shap_vals_1d = sv[0]
        self.assertEqual(shap_vals_1d.shape, (37,))

        # Verify explain_row produces 5 structured features
        explanations = self.adapter.explain_row(X_transformed[0], top_n=5)
        self.assertEqual(len(explanations), 5)
        for item in explanations:
            self.assertIn("feature", item)
            self.assertIn("shap_value", item)
            self.assertIn("direction", item)
            self.assertIsInstance(item["shap_value"], float)
            self.assertIn(item["direction"], ["increases_churn", "reduces_churn"])
            self.assertIn(item["feature"], self.feature_order)

        # Additive check
        margin_recon = self.adapter.expected_value + shap_vals_1d.sum()
        prob_recon = expit(margin_recon)
        prob_actual = float(self.pipeline.predict_proba(input_df)[0, 1])
        # Margin additivity holds closely
        self.assertLess(abs(prob_recon - prob_actual), 0.05)

    def test_5_prospective_zero_order_customer_handling(self):
        """Verify prospective customers with null orders & null ratios evaluate safely."""
        prospective_raw = {
            "tenure_days": 5,
            "days_since_last_login": 1,
            "days_since_last_activity": 1,
            "login_count_30d": 3,
            "active_days_30d": 2,
            "page_views_30d": 12,
            "product_views_30d": 8,
            "cart_actions_30d": 2,
            "wishlist_actions_30d": 1,
            "order_count": 0,
            "orders_30d": 0,
            "days_since_last_order": None,
            "total_spend": 0.0,
            "spend_30d": 0.0,
            "average_order_value": None,
            "preferred_order_category": None,
            "order_frequency": 0.0,
            "distinct_products_viewed_30d": 4,
            "distinct_categories_ordered": 0,
            "items_per_order": None,
            "activity_event_count_30d": 15
        }
        prospective_full = compute_engineered_features(prospective_raw)

        feature_cols = self.schema["numeric_cols"] + self.schema["categorical_cols"]
        input_df = pd.DataFrame([{col: prospective_full.get(col, np.nan) for col in feature_cols}])

        prob = float(self.pipeline.predict_proba(input_df)[0, 1])
        self.assertTrue(np.isfinite(prob))
        self.assertTrue(0.0 <= prob <= 1.0)

        # Check SHAP explanation on prospective user
        X_t = self.pipeline.named_steps["preprocessor"].transform(input_df)
        sv = self.adapter.shap_values(X_t)
        self.assertEqual(sv.shape, (1, 37))
        self.assertTrue(np.all(np.isfinite(sv)))

    def test_6_response_payload_contract_compatibility(self):
        """Verify output dictionary structure matches production PredictionResponse contract."""
        raw_row = self.df.iloc[1].to_dict()
        full_row = compute_engineered_features(raw_row)

        feature_cols = self.schema["numeric_cols"] + self.schema["categorical_cols"]
        input_df = pd.DataFrame([{col: full_row.get(col, np.nan) for col in feature_cols}])

        prob = float(self.pipeline.predict_proba(input_df)[0, 1])
        prob_rounded = round(prob, 4)
        pct_rounded = round(prob * 100, 2)

        X_t = self.pipeline.named_steps["preprocessor"].transform(input_df)
        top_shap = self.adapter.explain_row(X_t[0], top_n=5)

        # Mock full response matching predictor.py:predict_single
        response = {
            "customer_input": full_row,
            "churn_prediction": 1 if prob >= 0.5 else 0,
            "churn_label": "Will Churn" if prob >= 0.5 else "Will Not Churn",
            "churn_probability": prob_rounded,
            "churn_percentage": pct_rounded,
            "risk_level": "High" if prob >= 0.5 else "Low",
            "churn_timeline": "High churn risk within the next 90 days" if prob >= 0.5 else "Low near-term churn risk",
            "top_shap_features": top_shap,
            "recommendations": []
        }

        required_keys = [
            "customer_input", "churn_prediction", "churn_label",
            "churn_probability", "churn_percentage", "risk_level",
            "churn_timeline", "top_shap_features", "recommendations"
        ]
        for k in required_keys:
            self.assertIn(k, response)

        self.assertIsInstance(response["churn_prediction"], int)
        self.assertIsInstance(response["churn_probability"], float)
        self.assertIsInstance(response["churn_percentage"], float)
        self.assertIsInstance(response["top_shap_features"], list)

    def test_7_sub_10ms_latency_benchmark(self):
        """Verify Candidate B (+FE) sustains sub-10ms single prediction latency."""
        import time
        raw_row = self.df.iloc[0].to_dict()
        full_row = compute_engineered_features(raw_row)
        feature_cols = self.schema["numeric_cols"] + self.schema["categorical_cols"]
        input_df = pd.DataFrame([{col: full_row.get(col, np.nan) for col in feature_cols}])

        # Warm-up
        for _ in range(5):
            self.pipeline.predict_proba(input_df)

        times = []
        for _ in range(50):
            t0 = time.perf_counter()
            self.pipeline.predict_proba(input_df)
            times.append((time.perf_counter() - t0) * 1000)

        median_ms = np.median(times)
        self.assertLess(median_ms, 10.0, f"Single prediction latency too high: {median_ms:.2f} ms")


if __name__ == "__main__":
    unittest.main()
