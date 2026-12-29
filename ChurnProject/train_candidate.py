"""
train_candidate.py

Train and serialize the tuned candidate XGBoost churn model in an isolated artifact directory.
Uses customer-disjoint StratifiedGroupKFold cross-validation on the development cohort.
Leaves the active production model marker untouched (artifacts/active_model.txt remains 2b2147fd4057).
"""

import sys
import json
import numpy as np
import pandas as pd
from pathlib import Path
from sklearn.metrics import classification_report, confusion_matrix, roc_auc_score, average_precision_score, accuracy_score, precision_score, recall_score, f1_score

from utils.schema_inferrer import infer_schema
from backend.trainer import train_model, load_artifacts
from utils.config import get_active_model_dir, ARTIFACTS_BASE, ACTIVE_MODEL_FILE

EXPECTED_21_FEATURES = [
    "tenure_days",
    "days_since_last_login",
    "days_since_last_activity",
    "login_count_30d",
    "active_days_30d",
    "page_views_30d",
    "product_views_30d",
    "cart_actions_30d",
    "wishlist_actions_30d",
    "order_count",
    "orders_30d",
    "days_since_last_order",
    "total_spend",
    "spend_30d",
    "average_order_value",
    "preferred_order_category",
    "order_frequency",
    "distinct_products_viewed_30d",
    "distinct_categories_ordered",
    "items_per_order",
    "activity_event_count_30d",
]

CANDIDATE_DIR_NAME = "candidate_xgb_tuned"
CANDIDATE_PARAMS = {
    "n_estimators":     220,
    "max_depth":        3,
    "learning_rate":    0.04,
    "subsample":        0.85,
    "colsample_bytree": 0.75,
    "scale_pos_weight": 1.8,
    "reg_alpha":        1.5,
    "reg_lambda":       5.0,
    "min_child_weight": 6,
    "use_label_encoder": False,
    "eval_metric":      "logloss",
    "random_state":     42,
    "n_jobs":           -1,
}


def progress_logger(step: str, pct: int):
    bar = "=" * (pct // 5) + "-" * (20 - pct // 5)
    print(f"  [{bar}] {pct:3d}%  {step}")


def main():
    print("=" * 70)
    print(" LUMAWEAR CHURN MODEL CANDIDATE TRAINING — ISOLATED ARTIFACT RUN")
    print("=" * 70)

    # Pre-condition check: verify active production model
    initial_active = ACTIVE_MODEL_FILE.read_text().strip() if ACTIVE_MODEL_FILE.exists() else None
    print(f"Current active production model: {initial_active}")
    assert initial_active == "2b2147fd4057", f"Expected active model 2b2147fd4057, got {initial_active}"

    csv_path = Path("data/lumawear_churn_dataset.csv")
    if not csv_path.exists():
        csv_path = Path("../LumaWear-Ecommerce/backend/data/lumawear_churn_dataset.csv")

    if not csv_path.exists():
        raise FileNotFoundError(f"Dataset not found at {csv_path}")

    print(f"\n1. Loading dataset from: {csv_path}")
    df = pd.read_csv(csv_path)
    print(f"   Rows: {len(df):,}, Columns: {len(df.columns)}")

    # ── Schema Inference ──────────────────────────────────────────────────────
    print("\n2. Inferring schema with dynamic inferrer...")
    schema = infer_schema(df, dataset_name="LumaWear E-Commerce")

    assert schema["target_col"] == "churn", f"Target must be 'churn', got {schema['target_col']}"
    assert "user_id" in schema["drop_cols"], "user_id must be excluded in drop_cols"
    assert "as_of_date" in schema["drop_cols"], "as_of_date must be excluded in drop_cols"
    assert set(schema["feature_cols"]) == set(EXPECTED_21_FEATURES)
    assert schema["categorical_cols"] == ["preferred_order_category"]
    print("   [OK] Schema strictly matches all 21 LumaWear-native specifications.")

    # ── Model Training into Isolated Candidate Directory ──────────────────────
    candidate_artifacts_dir = ARTIFACTS_BASE / CANDIDATE_DIR_NAME
    print(f"\n3. Training candidate model into isolated directory: {candidate_artifacts_dir}")
    print(f"   Candidate hyperparameters: {CANDIDATE_PARAMS}")
    print(f"   Fit scope: dev (zero test contamination)")

    result = train_model(
        df=df,
        schema=schema,
        artifacts_dir=candidate_artifacts_dir,
        progress_callback=progress_logger,
        model_config=CANDIDATE_PARAMS,
        fit_scope="dev",
        model_version="3.0.0-candidate-groupcv",
        classification_threshold=0.50,
    )

    # ── Post-Training Validation ──────────────────────────────────────────────
    print("\n4. Validating candidate artifacts...")
    assert (candidate_artifacts_dir / "churn_pipeline.joblib").exists()
    assert (candidate_artifacts_dir / "shap_explainer.joblib").exists()
    assert (candidate_artifacts_dir / "feature_order.json").exists()
    assert (candidate_artifacts_dir / "feature_importance.json").exists()
    assert (candidate_artifacts_dir / "schema.json").exists()
    assert (candidate_artifacts_dir / "model_metadata.json").exists()

    candidate_artifacts = load_artifacts(candidate_artifacts_dir)
    pipeline = candidate_artifacts["pipeline"]
    feature_order = candidate_artifacts["feature_order"]
    metadata = candidate_artifacts["metadata"]

    assert len(feature_order) == 29, f"Expected 29 post-OHE features, got {len(feature_order)}"
    assert metadata["n_features_raw"] == 21, f"Expected 21 raw features, got {metadata['n_features_raw']}"
    assert metadata["auc_cv"] >= 0.80, f"Expected group CV AUC >= 0.80, got {metadata['auc_cv']}"

    # Critical constraint check: Ensure active_model.txt was NOT overwritten
    final_active = ACTIVE_MODEL_FILE.read_text().strip()
    assert final_active == "2b2147fd4057", f"VIOLATION: active_model.txt was modified to {final_active}!"
    print(f"   [OK] Production active model marker preserved: {final_active}")

    # ── Single Unbiased Test Evaluation ───────────────────────────────────────
    print("\n" + "=" * 70)
    print(" CANDIDATE VS BASELINE EVALUATION REPORT")
    print("=" * 70)
    print(f"Candidate Artifact Path: {candidate_artifacts_dir.resolve()}")
    print(f"Model Architecture:      {metadata['best_model']} (Tuned & Regularized)")
    print(f"Feature Dimensions:      21 raw features -> 29 post-OHE features")
    print(f"Fit Scope:               dev (Fitted strictly on 870 dev customers, 0 test leakage)")
    print(f"\n--- Cross-Validation Metrics (Development Cohort: 870 Customers, 6,264 Rows) ---")
    print(f"- Group-Aware CV ROC-AUC:    {result['auc_cv']:.4f} +/- {result.get('auc_cv_std', 0.0):.4f}")
    print(f"- Row-Level CV ROC-AUC:      {result.get('auc_cv_row', 'N/A')} (Leaky historical reference)")
    print(f"- Optimal Dev F1 Threshold:  {result['evaluation'].get('optimal_f1_threshold_dev', 0.50):.2f}")
    print(f"\n--- Genuine Held-Out Test Metrics (Frozen Cohort: 226 Customers, 1,648 Rows) ---")
    print(f"- Test ROC-AUC:              {result['auc_test']:.4f} (Baseline: 0.7955)")
    print(f"- Test PR-AUC:               {result.get('pr_auc_test', 0.0):.4f} (Baseline: 0.6150)")
    print(f"- Test Accuracy (0.50):      {result.get('accuracy_test', 0.0)*100:.2f}% (Baseline: 78.82%)")
    print(f"- Test Precision (0.50):     {result.get('precision_test', 0.0)*100:.2f}% (Baseline: 61.99%)")
    print(f"- Test Recall (0.50):        {result.get('recall_test', 0.0)*100:.2f}% (Baseline: 69.39%)")
    print(f"- Test F1-Score (0.50):      {result.get('f1_test', 0.0):.4f} (Baseline: 0.6548)")
    cm = result.get("confusion_matrix_test", {})
    print(f"- Test Confusion Matrix (0.50): TN={cm.get('tn')}, FP={cm.get('fp')}, FN={cm.get('fn')}, TP={cm.get('tp')}")

    # Top SHAP features
    print(f"\nTop 8 Global Features by SHAP Importance:")
    for feat, score in list(result["feature_importance"].items())[:8]:
        bar = "#" * int(score * 300)
        print(f"  {feat:<35} {score:.4f}  {bar}")

    print("\n" + "=" * 70)
    print(" CANDIDATE TRAINING & VALIDATION COMPLETE — ACTIVE MODEL UNTOUCHED")
    print("=" * 70)


if __name__ == "__main__":
    main()
