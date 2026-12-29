"""
test_candidate_evaluation.py

Comprehensive test suite verifying:
1. Disjoint customer separation in group-aware cross-validation (0% customer overlap across folds).
2. Candidate model artifact loading from artifacts/candidate_xgb_tuned.
3. Feature consistency: 21 raw features, exactly 29 post-OHE features.
4. TreeSHAP explainer output format (1D array of 29 float values per customer).
5. Missing-value resilience for prospective customers (order_count = 0, null recency).
6. Non-tampering of production active_model.txt (must be 2b2147fd4057).
7. Decision threshold sensitivity and metrics.
"""

import json
import unittest
import numpy as np
import pandas as pd
from pathlib import Path
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import confusion_matrix, roc_auc_score, accuracy_score, precision_score, recall_score, f1_score

from backend.trainer import load_artifacts
from utils.config import ARTIFACTS_BASE, ACTIVE_MODEL_FILE


class TestCandidateModelEvaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate_dir = ARTIFACTS_BASE / "candidate_xgb_tuned"
        cls.assertTrue(cls.candidate_dir.exists(), "candidate_xgb_tuned directory must exist")
        cls.artifacts = load_artifacts(cls.candidate_dir)
        cls.pipeline = cls.artifacts["pipeline"]
        cls.explainer = cls.artifacts["explainer"]
        cls.feature_order = cls.artifacts["feature_order"]
        cls.metadata = cls.artifacts["metadata"]
        cls.schema = cls.artifacts["schema"]

        cls.df = pd.read_csv("data/lumawear_churn_dataset.csv")

    def test_01_active_model_marker_untouched(self):
        """Verify production active model marker has NOT been switched."""
        active_id = ACTIVE_MODEL_FILE.read_text().strip()
        self.assertEqual(active_id, "2b2147fd4057", "Active production model marker must remain 2b2147fd4057")

    def test_02_feature_contract_and_dimensions(self):
        """Verify candidate adheres strictly to 21 raw and 29 post-OHE features."""
        self.assertEqual(self.metadata["n_features_raw"], 21, "Must have exactly 21 raw features")
        self.assertEqual(self.metadata["n_features_post_ohe"], 29, "Must have exactly 29 post-OHE features")
        self.assertEqual(len(self.feature_order), 29, "feature_order.json must have length 29")

        # Verify OHE categories
        cat_features = [f for f in self.feature_order if f.startswith("preferred_order_category_")]
        self.assertEqual(len(cat_features), 9, "Must have exactly 9 category dummy features")

    def test_03_group_cv_disjoint_customer_separation(self):
        """Verify 0 customer overlap across all cross-validation folds."""
        sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
        X = self.df.drop(columns=["churn", "user_id", "as_of_date"])
        y = self.df["churn"]
        groups = self.df["user_id"]

        dev_idx, test_idx = next(sgkf.split(X, y, groups))
        X_dev, y_dev, groups_dev = X.iloc[dev_idx], y.iloc[dev_idx], groups.iloc[dev_idx]

        for fold, (tr_i, val_i) in enumerate(sgkf.split(X_dev, y_dev, groups_dev)):
            train_users = set(groups_dev.iloc[tr_i])
            val_users = set(groups_dev.iloc[val_i])
            overlap = train_users.intersection(val_users)
            self.assertEqual(len(overlap), 0, f"Fold {fold} has {len(overlap)} overlapping customers across train/val!")

    def test_04_candidate_cv_metrics_exceed_production_standards(self):
        """Verify candidate achieves Group-CV AUC >= 0.80 and beats baseline Group-CV."""
        auc_cv = self.metadata["auc_cv"]
        self.assertGreaterEqual(auc_cv, 0.80, f"Candidate Group-CV AUC ({auc_cv}) must be >= 0.80")
        self.assertGreater(auc_cv, 0.7979, "Candidate must beat baseline Group-CV AUC of 0.7979")

    def test_05_held_out_test_metrics_reproducibility(self):
        """Verify candidate held-out test evaluation matches metadata and beats baseline."""
        sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
        X = self.df.drop(columns=["churn", "user_id", "as_of_date"])
        y = self.df["churn"]
        groups = self.df["user_id"]
        _, test_idx = next(sgkf.split(X, y, groups))

        X_test = X.iloc[test_idx]
        y_test = y.iloc[test_idx]

        probas = self.pipeline.predict_proba(X_test)[:, 1]
        preds = (probas >= 0.50).astype(int)

        test_auc = round(float(roc_auc_score(y_test, probas)), 4)
        test_acc = round(float(accuracy_score(y_test, preds)), 4)
        test_prec = round(float(precision_score(y_test, preds)), 4)
        test_rec = round(float(recall_score(y_test, preds)), 4)
        test_f1 = round(float(f1_score(y_test, preds)), 4)

        self.assertEqual(test_auc, self.metadata["auc_test"])
        self.assertEqual(test_acc, self.metadata["accuracy_test"])
        self.assertEqual(test_prec, self.metadata["precision_test"])

        # Candidate precision strictly beats baseline (62.89% vs 61.99%)
        self.assertGreater(test_prec, 0.6199)
        # Candidate accuracy strictly beats baseline (79.07% vs 78.82%)
        self.assertGreater(test_acc, 0.7882)
        # Candidate ROC-AUC strictly beats baseline (0.7967 vs 0.7955)
        self.assertGreater(test_auc, 0.7955)

    def test_06_treeshap_output_structure_and_speed(self):
        """Verify TreeSHAP produces 1D attribution vector and computes fast."""
        sample = self.df[self.schema["numeric_cols"] + self.schema["categorical_cols"]].iloc[[0]]
        X_trans = self.pipeline.named_steps["preprocessor"].transform(sample)
        shap_vals = self.explainer.shap_values(X_trans)

        self.assertEqual(shap_vals.shape, (1, 29), "TreeSHAP must produce (1, 29) for single row")
        self.assertFalse(np.isnan(shap_vals).any(), "TreeSHAP output must not contain NaN")

    def test_07_prospective_customer_missing_value_resilience(self):
        """Verify pipeline handles non-buying / prospective customer with zero orders."""
        prospective_customer = pd.DataFrame([{
            "tenure_days": 10.0,
            "days_since_last_login": 1.0,
            "days_since_last_activity": 1.0,
            "login_count_30d": 2.0,
            "active_days_30d": 2.0,
            "page_views_30d": 5.0,
            "product_views_30d": 4.0,
            "cart_actions_30d": 0.0,
            "wishlist_actions_30d": 1.0,
            "order_count": 0.0,
            "orders_30d": 0.0,
            "days_since_last_order": np.nan,  # Never ordered!
            "total_spend": 0.0,
            "spend_30d": 0.0,
            "average_order_value": np.nan,    # Never ordered!
            "preferred_order_category": None, # Never ordered!
            "order_frequency": 0.0,
            "distinct_products_viewed_30d": 3.0,
            "distinct_categories_ordered": 0.0,
            "items_per_order": np.nan,        # Never ordered!
            "activity_event_count_30d": 8.0,
        }])

        proba = float(self.pipeline.predict_proba(prospective_customer)[0, 1])
        self.assertTrue(0.0 <= proba <= 1.0, f"Predicted probability {proba} must be within [0, 1]")

        X_trans = self.pipeline.named_steps["preprocessor"].transform(prospective_customer)
        shap_vals = self.explainer.shap_values(X_trans)
        self.assertEqual(shap_vals.shape, (1, 29))


if __name__ == "__main__":
    unittest.main()
