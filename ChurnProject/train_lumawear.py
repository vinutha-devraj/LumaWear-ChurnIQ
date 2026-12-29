"""
train_lumawear.py

Train and serialize the LumaWear-native XGBoost churn model.
Uses schema_inferrer to auto-detect the 21 LumaWear features,
trains with customer-grouped validation, computes SHAP values, and serializes
the result to a candidate artifact. Promotion requires the explicit --promote flag.
"""

import argparse
import pandas as pd
from pathlib import Path

from utils.schema_inferrer import infer_schema
from backend.trainer import train_model, load_artifacts
from utils.config import set_active_model, get_active_model_dir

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


def progress_logger(step: str, pct: int):
    bar = "=" * (pct // 5) + "-" * (20 - pct // 5)
    print(f"  [{bar}] {pct:3d}%  {step}")


def main():
    parser = argparse.ArgumentParser(description="Train a customer-grouped churn model candidate.")
    parser.add_argument(
        "--promote",
        action="store_true",
        help="Set the newly trained candidate as active after training. Use only after independent validation.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Candidate artifact directory (defaults to artifacts/candidate_xgb_groupcv_<dataset-hash>).",
    )
    args = parser.parse_args()

    print("=" * 65)
    print(" LUMAWEAR CHURN MODEL TRAINING — PHASE 3")
    print("=" * 65)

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

    print(f"   Dataset hash:         {schema['dataset_hash']}")
    print(f"   Target column:        {schema['target_col']}")
    print(f"   ID columns:           {schema['id_cols']}")
    print(f"   Datetime columns:     {schema['datetime_cols']}")
    print(f"   Drop columns:         {schema['drop_cols']}")
    print(f"   Numeric features:     {len(schema['numeric_cols'])}")
    print(f"   Categorical features: {len(schema['categorical_cols'])}")
    print(f"   Total model features: {len(schema['feature_cols'])}")
    print(f"   Churn rate:           {schema['churn_rate']}%")
    print(f"   Class balance:        {schema['class_balance']}")

    # Validation of inferred schema against strict LumaWear specifications
    assert schema["target_col"] == "churn", f"Target must be 'churn', got {schema['target_col']}"
    assert "user_id" in schema["drop_cols"], "user_id must be excluded in drop_cols"
    assert "as_of_date" in schema["drop_cols"], "as_of_date must be excluded in drop_cols"
    assert set(schema["feature_cols"]) == set(EXPECTED_21_FEATURES), (
        f"Feature columns mismatch!\nExpected: {set(EXPECTED_21_FEATURES)}\nGot: {set(schema['feature_cols'])}"
    )
    assert schema["categorical_cols"] == ["preferred_order_category"], (
        f"Expected ['preferred_order_category'], got {schema['categorical_cols']}"
    )
    print("   [OK] Schema matches all 21 LumaWear-native specifications exactly.")

    # ── Model Training ────────────────────────────────────────────────────────
    artifacts_dir = (
        Path(args.output_dir)
        if args.output_dir
        else Path("artifacts") / f"candidate_xgb_groupcv_{schema['dataset_hash']}"
    )
    print(f"\n3. Training XGBoost model with 5-fold CV into {artifacts_dir}...")

    result = train_model(
        df=df,
        schema=schema,
        artifacts_dir=artifacts_dir,
        progress_callback=progress_logger,
    )

    # ── Validation & Evaluation ───────────────────────────────────────────────
    print("\n4. Loading candidate artifacts and verifying inference...")
    artifacts = load_artifacts(artifacts_dir)
    pipeline = artifacts["pipeline"]

    X = df[schema["numeric_cols"] + schema["categorical_cols"]]
    y = df[schema["target_col"]].astype(int)

    print("\n" + "=" * 65)
    print(" TRAINING & EVALUATION REPORT")
    print("=" * 65)
    print(f"- Dataset Identifier (Hash): {result['dataset_hash']}")
    print(f"- Total Dataset Rows:        {result['n_rows']:,}")
    print(f"- Raw Feature Count:         {result['n_features']} (20 numeric, 1 categorical)")
    print(f"- Post-OHE Feature Count:    {len(result['feature_order'])}")
    print(f"- Churn Class Distribution:  churn=0: {(y == 0).sum():,} ({(y == 0).mean()*100:.2f}%), churn=1: {(y == 1).sum():,} ({(y == 1).mean()*100:.2f}%)")
    print("\n--- Model Generalization & Overfitting Audit ---")
    print(f"- Dev In-Sample Train ROC-AUC: {result['auc_train']:.4f}")
    print(f"- 5-Fold Row-Level CV ROC-AUC: {result.get('auc_cv_row', 0.0):.4f} +- {result.get('auc_cv_row_std', 0.0):.4f}")
    if result.get("auc_cv_group"):
        print(f"- 5-Fold Group-Level CV ROC-AUC: {result['auc_cv_group']:.4f} +- {result.get('auc_cv_group_std', 0.0):.4f}")
    print(f"- Overfitting Gap (Train - CV): {result.get('overfit_gap', 0.0):.4f}")
    print("\n--- Historical Holdout Diagnostics (Not an Independent Test) ---")
    print("This cohort has been inspected in prior development; do not treat these values as an unbiased final test score.")
    eval_info = result.get("evaluation", {})
    print(f"- Test Cohort Size:          {eval_info.get('test_rows', 'N/A')} rows ({eval_info.get('test_customers', 'N/A')} unique customers)")
    print(f"- Diagnostic ROC-AUC:        {result['auc_test']:.4f}")
    print(f"- Diagnostic PR-AUC:         {result.get('pr_auc_test', 0.0):.4f}")
    print(f"- Diagnostic Accuracy:       {result.get('accuracy_test', 0.0)*100:.2f}%")
    print(f"- Diagnostic Precision:      {result.get('precision_test', 0.0):.4f}")
    print(f"- Diagnostic Recall:         {result.get('recall_test', 0.0):.4f}")
    print(f"- Diagnostic F1-Score:       {result.get('f1_test', 0.0):.4f}")
    cm_test = result.get("confusion_matrix_test", {})
    print(f"\nDiagnostic Confusion Matrix (threshold = {result['classification_threshold']:.2f}):")
    print(f"  TN: {cm_test.get('tn', 0):,}  |  FP: {cm_test.get('fp', 0):,}")
    print(f"  FN: {cm_test.get('fn', 0):,}  |  TP: {cm_test.get('tp', 0):,}")
    print(f"- Training Duration:         {result['duration_seconds']}s")
    print(f"- Artifact Directory:        {artifacts_dir.resolve()}")

    print("\nTop 10 Features by Global SHAP Importance:")
    for feat, score in list(result["feature_importance"].items())[:10]:
        bar = "#" * int(score * 300)
        print(f"  {feat:<35} {score:.4f}  {bar}")

    # ── Artifact Validation ───────────────────────────────────────────────────
    print("\n5. Validating serialized artifacts integrity...")
    assert (artifacts_dir / "churn_pipeline.joblib").exists(), "churn_pipeline.joblib missing"
    assert (artifacts_dir / "shap_explainer.joblib").exists(), "shap_explainer.joblib missing"
    assert (artifacts_dir / "feature_order.json").exists(), "feature_order.json missing"
    assert (artifacts_dir / "feature_importance.json").exists(), "feature_importance.json missing"
    assert (artifacts_dir / "schema.json").exists(), "schema.json missing"
    assert (artifacts_dir / "model_metadata.json").exists(), "model_metadata.json missing"

    # Test single-row inference
    sample_row = X.iloc[[0]]
    sample_proba = pipeline.predict_proba(sample_row)[0, 1]
    print(f"   [OK] Sample prediction test passed: P(churn) = {sample_proba:.4f}")

    # ── Set Active Model ──────────────────────────────────────────────────────
    if args.promote:
        print(f"\n6. Promoting candidate '{artifacts_dir.name}' as requested...")
        set_active_model(artifacts_dir.name)
        active_dir = get_active_model_dir()
        print(f"   [OK] Active model is now: {active_dir.name}")
    else:
        print("\n6. Candidate remains inactive. Promote only after a genuinely independent evaluation.")

    print("\n" + "=" * 65)
    print(" PHASE 3 COMPLETE: LUMAWEAR MODEL CANDIDATE TRAINED")
    print("=" * 65)


if __name__ == "__main__":
    main()
