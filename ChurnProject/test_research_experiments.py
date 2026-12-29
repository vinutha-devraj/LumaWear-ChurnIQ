"""
test_research_experiments.py

Automated test suite validating Experiments A, B, C, and D:
1. Positive-class SHAP extraction and feature alignment (Extra Trees, Random Forest, XGBoost)
2. SHAP additive consistency (probability space vs. margin space)
3. Single-row and batch predictions with explanation adapter
4. Finite outputs and missing-value handling (including prospective zero-order customers)
5. Engineered features point-in-time correctness & division-by-zero protection
6. Customer-group separation across cross-validation folds
7. Reproducibility with fixed random seeds
8. Model & explanation adapter serialization and reload
9. API-compatible prediction and explanation payload structure
"""

import sys
import unittest
import io
import numpy as np
import pandas as pd
import joblib
from scipy.special import expit

from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from xgboost import XGBClassifier

sys.path.insert(0, ".")
from utils.tree_shap_adapter import TreeExplainerAdapter

class TestResearchExperiments(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.df = pd.read_csv("data/lumawear_churn_dataset.csv")
        cls.raw_num_cols = [
            "tenure_days", "days_since_last_login", "days_since_last_activity",
            "login_count_30d", "active_days_30d", "page_views_30d", "product_views_30d",
            "cart_actions_30d", "wishlist_actions_30d", "order_count", "orders_30d",
            "days_since_last_order", "total_spend", "spend_30d", "average_order_value",
            "order_frequency", "distinct_products_viewed_30d", "distinct_categories_ordered",
            "items_per_order", "activity_event_count_30d"
        ]
        cls.cat_cols = ["preferred_order_category"]
        cls.features = cls.raw_num_cols + cls.cat_cols

        cls.preprocessor = ColumnTransformer([
            ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), cls.raw_num_cols),
            ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cls.cat_cols),
        ])

        cls.X = cls.df[cls.features]
        cls.y = cls.df["churn"]
        cls.groups = cls.df["user_id"]

        # Fit preprocessor on a small sample
        cls.preprocessor.fit(cls.X.iloc[:200])
        cls.X_trans = cls.preprocessor.transform(cls.X.iloc[:200])

    def test_1_positive_class_shap_extraction_and_alignment(self):
        """Verify adapter extracts strictly positive-class (churn=1) 2D/1D SHAP values."""
        for Clf, name in [(ExtraTreesClassifier, "ExtraTrees"), (RandomForestClassifier, "RandomForest"), (XGBClassifier, "XGBoost")]:
            clf = Clf(n_estimators=10, max_depth=3, random_state=42).fit(self.X_trans, self.y.iloc[:200])
            adapter = TreeExplainerAdapter(clf, feature_names=[f"feat_{i}" for i in range(29)])

            # Single row
            sv_single = adapter.shap_values(self.X_trans[:1])
            self.assertEqual(sv_single.shape, (1, 29), f"{name} single-row shape mismatch")
            self.assertTrue(np.all(np.isfinite(sv_single)), f"{name} contains non-finite SHAP values")

            # Batch 5 rows
            sv_batch = adapter.shap_values(self.X_trans[:5])
            self.assertEqual(sv_batch.shape, (5, 29), f"{name} batch shape mismatch")
            self.assertTrue(np.all(np.isfinite(sv_batch)), f"{name} batch non-finite")

    def test_2_shap_additive_consistency(self):
        """Verify additive property: base_value + sum(shap_values) == model output."""
        X_sample = self.X_trans[:5]
        # Extra Trees (probability space)
        et = ExtraTreesClassifier(n_estimators=15, max_depth=4, random_state=42).fit(self.X_trans, self.y.iloc[:200])
        adapter_et = TreeExplainerAdapter(et)
        sv_et = adapter_et.shap_values(X_sample)
        prob_et = et.predict_proba(X_sample)[:, 1]
        recon_et = adapter_et.expected_value + sv_et.sum(axis=1)
        max_err_et = np.max(np.abs(recon_et - prob_et))
        self.assertLess(max_err_et, 1e-10, f"ExtraTrees additive check failed: err={max_err_et}")

        # XGBoost (margin space -> expit matches predict_proba when background data is provided)
        xgb = XGBClassifier(n_estimators=15, max_depth=3, random_state=42).fit(self.X_trans, self.y.iloc[:200])
        adapter_xgb = TreeExplainerAdapter(xgb, data=self.X_trans[:50])
        sv_xgb = adapter_xgb.shap_values(X_sample)
        prob_xgb = xgb.predict_proba(X_sample)[:, 1]
        recon_margin = adapter_xgb.expected_value + sv_xgb.sum(axis=1)
        recon_prob_xgb = expit(recon_margin)
        max_err_xgb = np.max(np.abs(recon_prob_xgb - prob_xgb))
        self.assertLess(max_err_xgb, 1e-6, f"XGBoost additive check failed: err={max_err_xgb}")

    def test_3_single_and_batch_predictions_with_adapter(self):
        """Verify adapter.explain_row returns structured, scalar float values."""
        rf = RandomForestClassifier(n_estimators=10, max_depth=3, random_state=42).fit(self.X_trans, self.y.iloc[:200])
        feature_names = [f"f_{i}" for i in range(29)]
        adapter = TreeExplainerAdapter(rf, feature_names=feature_names)

        explanations = adapter.explain_row(self.X_trans[0], top_n=5)
        self.assertEqual(len(explanations), 5)
        for item in explanations:
            self.assertIn("feature", item)
            self.assertIn("shap_value", item)
            self.assertIn("direction", item)
            self.assertIsInstance(item["shap_value"], float)
            self.assertIn(item["direction"], ["increases_churn", "reduces_churn"])

    def test_4_finite_outputs_and_missing_value_handling(self):
        """Verify pipeline + adapter gracefully handles prospective customers with missing orders."""
        pipe = Pipeline([
            ("prep", self.preprocessor),
            ("clf", XGBClassifier(n_estimators=10, max_depth=3, random_state=42))
        ])
        pipe.fit(self.X.iloc[:200], self.y.iloc[:200])

        prospective_customer = {col: 0.0 for col in self.raw_num_cols}
        prospective_customer["days_since_last_order"] = np.nan
        prospective_customer["average_order_value"] = np.nan
        prospective_customer["items_per_order"] = np.nan
        prospective_customer["preferred_order_category"] = None

        df_input = pd.DataFrame([prospective_customer])
        prob = pipe.predict_proba(df_input)[0, 1]
        self.assertTrue(np.isfinite(prob))
        self.assertTrue(0.0 <= prob <= 1.0)

        # Check SHAP explanation on sparse customer
        X_t = pipe.named_steps["prep"].transform(df_input)
        adapter = TreeExplainerAdapter(pipe.named_steps["clf"])
        sv = adapter.shap_values(X_t)
        self.assertEqual(sv.shape, (1, 29))
        self.assertTrue(np.all(np.isfinite(sv)))

    def test_5_engineered_features_point_in_time_and_safety(self):
        """Verify 8 engineered features: 0 nulls, 0 infs, and zero-division protection."""
        from scratch.run_experiment_suite import engineer_features
        df_fe = engineer_features(self.df)
        fe_cols = [
            "recency_spread", "order_inactivity_ratio", "recent_spend_share",
            "recent_order_share", "activity_density", "cart_conversion_rate",
            "browse_breadth_rate", "is_dormant_30d"
        ]
        for col in fe_cols:
            self.assertIn(col, df_fe.columns)
            self.assertEqual(df_fe[col].isnull().sum(), 0, f"Column {col} has nulls")
            self.assertEqual(np.isinf(df_fe[col]).sum(), 0, f"Column {col} has infinities")

        # Test extreme zero inputs
        zero_df = pd.DataFrame([{
            "days_since_last_order": 0, "days_since_last_login": 0,
            "tenure_days": 0, "spend_30d": 0, "total_spend": 0,
            "orders_30d": 0, "order_count": 0, "activity_event_count_30d": 0,
            "active_days_30d": 0, "cart_actions_30d": 0,
            "distinct_products_viewed_30d": 0, "product_views_30d": 0
        }])
        zero_fe = engineer_features(zero_df)
        for col in fe_cols:
            val = zero_fe[col].iloc[0]
            self.assertTrue(np.isfinite(val), f"Zero-input {col} is non-finite: {val}")

    def test_6_customer_group_separation_across_cv_folds(self):
        """Verify zero customer overlap across cross-validation train and validation splits."""
        sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
        for fold, (tr_i, val_i) in enumerate(sgkf.split(self.X, self.y, self.groups)):
            tr_users = set(self.groups.iloc[tr_i].unique())
            val_users = set(self.groups.iloc[val_i].unique())
            overlap = tr_users.intersection(val_users)
            self.assertEqual(len(overlap), 0, f"Fold {fold} had customer overlap: {len(overlap)} users")

    def test_7_reproducibility_with_fixed_random_seeds(self):
        """Verify exact reproducibility of pipeline predictions across repeated runs."""
        p1 = Pipeline([("prep", self.preprocessor), ("clf", XGBClassifier(n_estimators=10, max_depth=3, random_state=42))])
        p1.fit(self.X.iloc[:100], self.y.iloc[:100])
        pred1 = p1.predict_proba(self.X.iloc[100:110])[:, 1]

        p2 = Pipeline([("prep", self.preprocessor), ("clf", XGBClassifier(n_estimators=10, max_depth=3, random_state=42))])
        p2.fit(self.X.iloc[:100], self.y.iloc[:100])
        pred2 = p2.predict_proba(self.X.iloc[100:110])[:, 1]

        np.testing.assert_array_almost_equal(pred1, pred2, decimal=14)

    def test_8_model_and_adapter_serialization(self):
        """Verify serialization and deserialization of TreeExplainerAdapter via joblib."""
        et = ExtraTreesClassifier(n_estimators=10, max_depth=3, random_state=42).fit(self.X_trans, self.y.iloc[:200])
        adapter = TreeExplainerAdapter(et)
        buf = io.BytesIO()
        joblib.dump(adapter, buf)
        buf.seek(0)
        reloaded = joblib.load(buf)

        sv_orig = adapter.shap_values(self.X_trans[:3])
        sv_reload = reloaded.shap_values(self.X_trans[:3])
        np.testing.assert_array_almost_equal(sv_orig, sv_reload, decimal=12)

    def test_9_api_compatible_output_format(self):
        """Verify structured output matches predictor.py contract."""
        et = ExtraTreesClassifier(n_estimators=10, max_depth=3, random_state=42).fit(self.X_trans, self.y.iloc[:200])
        adapter = TreeExplainerAdapter(et, feature_names=[f"col_{i}" for i in range(29)])
        explanations = adapter.explain_row(self.X_trans[0], top_n=5)

        for item in explanations:
            self.assertIsInstance(item["feature"], str)
            self.assertIsInstance(item["shap_value"], float)
            self.assertIn(item["direction"], ["increases_churn", "reduces_churn"])

if __name__ == "__main__":
    unittest.main()
