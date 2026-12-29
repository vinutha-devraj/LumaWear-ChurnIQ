"""
train_candidate_fe.py

Trains and packages the Phase 2 isolated Candidate B (+8 Engineered Features) model.
Directory: ChurnProject/artifacts/candidate_xgb_fe/

Guarantees:
- Disjoint customer-grouped cross-validation (870 customers, 6,264 development rows)
- Preprocessing fit inside each fold partition
- Identical folds and seeds as baseline Candidate B
- TreeSHAP explainer generation and compatibility verification
- Does NOT touch artifacts/2b2147fd4057/ or artifacts/active_model.txt
"""

import sys
import os
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
import joblib
import shap

from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from xgboost import XGBClassifier
from sklearn.metrics import (
    roc_auc_score, average_precision_score, accuracy_score,
    precision_score, recall_score, f1_score, confusion_matrix,
    brier_score_loss
)

sys.path.insert(0, ".")
from utils.feature_engineering import (
    RAW_NUM_COLS,
    CAT_COLS,
    RAW_FEATURES,
    ENGINEERED_FEATURE_NAMES,
    ALL_NUM_COLS_V2,
    ALL_FEATURES_V2,
    compute_engineered_features_df,
)
from utils.tree_shap_adapter import TreeExplainerAdapter

OUTPUT_DIR = Path("artifacts/candidate_xgb_fe")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

print("=" * 80)
print("TRAINING EXPERIMENTAL CANDIDATE B (+8 ENGINEERED FEATURES)")
print("Target Directory: artifacts/candidate_xgb_fe/")
print("=" * 80)

# 1. Load Dataset
df = pd.read_csv("data/lumawear_churn_dataset.csv")
print(f"Loaded dataset: {len(df)} rows across {df['user_id'].nunique()} unique customers.")

# 2. Compute Point-in-Time Engineered Features
df_fe = compute_engineered_features_df(df)
print(f"Engineered {len(ENGINEERED_FEATURE_NAMES)} features: {ENGINEERED_FEATURE_NAMES}")

# 3. Outer StratifiedGroupKFold Split to Isolate Dev Cohort
sgkf_outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
X_raw = df[RAW_FEATURES]
X_fe = df_fe[ALL_FEATURES_V2]
y = df["churn"]
groups = df["user_id"]

dev_idx, test_idx = next(sgkf_outer.split(X_raw, y, groups))
X_dev_raw = X_raw.iloc[dev_idx].copy()
X_dev_fe = X_fe.iloc[dev_idx].copy()
y_dev = y.iloc[dev_idx].copy()
groups_dev = groups.iloc[dev_idx].copy()

print(f"Development Cohort: {len(X_dev_fe)} rows across {groups_dev.nunique()} customers. Churn rate: {y_dev.mean()*100:.2f}%")

# 4. Preprocessors
def get_raw_preprocessor():
    return ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), RAW_NUM_COLS),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), CAT_COLS),
    ], remainder="drop")

def get_fe_preprocessor():
    return ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), ALL_NUM_COLS_V2),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), CAT_COLS),
    ], remainder="drop")

# Hyperparameters for Candidate B
cand_b_params = {
    "n_estimators": 220,
    "max_depth": 3,
    "learning_rate": 0.04,
    "subsample": 0.85,
    "colsample_bytree": 0.75,
    "scale_pos_weight": 1.8,
    "reg_alpha": 1.5,
    "reg_lambda": 5.0,
    "min_child_weight": 6,
    "random_state": 42,
    "n_jobs": -1,
    "eval_metric": "logloss"
}

# 5. Customer-Grouped Cross-Validation (Fair Head-to-Head Comparison)
cv_inner = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)

def evaluate_cv(X_data, preprocessor_fn, name):
    metrics = []
    oof_proba = np.zeros(len(y_dev))
    for fold, (tr_i, val_i) in enumerate(cv_inner.split(X_data, y_dev, groups_dev)):
        pipe = Pipeline([("prep", preprocessor_fn()), ("clf", XGBClassifier(**cand_b_params))])
        pipe.fit(X_data.iloc[tr_i], y_dev.iloc[tr_i])
        proba = pipe.predict_proba(X_data.iloc[val_i])[:, 1]
        pred = (proba >= 0.50).astype(int)
        oof_proba[val_i] = proba

        metrics.append({
            "fold": fold + 1,
            "roc_auc": float(roc_auc_score(y_dev.iloc[val_i], proba)),
            "pr_auc": float(average_precision_score(y_dev.iloc[val_i], proba)),
            "accuracy": float(accuracy_score(y_dev.iloc[val_i], pred)),
            "precision": float(precision_score(y_dev.iloc[val_i], pred, zero_division=0)),
            "recall": float(recall_score(y_dev.iloc[val_i], pred)),
            "f1": float(f1_score(y_dev.iloc[val_i], pred)),
            "brier": float(brier_score_loss(y_dev.iloc[val_i], proba)),
        })
    return metrics, oof_proba

print("\nRunning 5-Fold Customer-Grouped CV...")
metrics_raw, oof_raw = evaluate_cv(X_dev_raw, get_raw_preprocessor, "Candidate B (Raw 21)")
metrics_fe, oof_fe = evaluate_cv(X_dev_fe, get_fe_preprocessor, "Candidate B (+8 FE)")

auc_raw = [m["roc_auc"] for m in metrics_raw]
auc_fe = [m["roc_auc"] for m in metrics_fe]
pr_raw = [m["pr_auc"] for m in metrics_raw]
pr_fe = [m["pr_auc"] for m in metrics_fe]
f1_raw = [m["f1"] for m in metrics_raw]
f1_fe = [m["f1"] for m in metrics_fe]

print("\n--- 5-Fold Group-CV Comparison (Development Set) ---")
print(f"Candidate B (Raw 21 Features, 29 post-OHE):")
print(f"  ROC-AUC: {np.mean(auc_raw):.4f} +/- {np.std(auc_raw):.4f} (Folds: {[round(x, 4) for x in auc_raw]})")
print(f"  PR-AUC:  {np.mean(pr_raw):.4f} +/- {np.std(pr_raw):.4f}")
print(f"  F1:      {np.mean(f1_raw):.4f} +/- {np.std(f1_raw):.4f}")
print(f"  Brier:   {np.mean([m['brier'] for m in metrics_raw]):.4f}")

print(f"\nCandidate B (+8 Engineered Features, 37 post-OHE):")
print(f"  ROC-AUC: {np.mean(auc_fe):.4f} +/- {np.std(auc_fe):.4f} (Folds: {[round(x, 4) for x in auc_fe]})")
print(f"  PR-AUC:  {np.mean(pr_fe):.4f} +/- {np.std(pr_fe):.4f}")
print(f"  F1:      {np.mean(f1_fe):.4f} +/- {np.std(f1_fe):.4f}")
print(f"  Brier:   {np.mean([m['brier'] for m in metrics_fe]):.4f}")

delta_auc = np.mean(auc_fe) - np.mean(auc_raw)
print(f"\nEmpirical Delta from 8 Engineered Features: {delta_auc:+.4f} Group-CV ROC-AUC")

# Select the operational threshold using development-only grouped OOF scores.
threshold_curve = []
best_threshold = 0.50
best_threshold_f1 = -1.0
for threshold in np.arange(0.10, 0.91, 0.01):
    threshold_pred = (oof_fe >= threshold).astype(int)
    threshold_f1 = float(f1_score(y_dev, threshold_pred))
    threshold_cm = confusion_matrix(y_dev, threshold_pred)
    threshold_curve.append({
        "threshold": round(float(threshold), 2),
        "accuracy": float(accuracy_score(y_dev, threshold_pred)),
        "precision": float(precision_score(y_dev, threshold_pred, zero_division=0)),
        "recall": float(recall_score(y_dev, threshold_pred)),
        "f1": threshold_f1,
        "confusion_matrix": {
            "tn": int(threshold_cm[0, 0]),
            "fp": int(threshold_cm[0, 1]),
            "fn": int(threshold_cm[1, 0]),
            "tp": int(threshold_cm[1, 1]),
        },
    })
    if threshold_f1 > best_threshold_f1:
        best_threshold = round(float(threshold), 2)
        best_threshold_f1 = threshold_f1

print(f"Selected development OOF F1 threshold: {best_threshold:.2f} (F1={best_threshold_f1:.4f})")

# 6. Fit Final Pipeline on Full Development Set
print("\nFitting final Candidate B (+FE) pipeline on all 870 dev customers...")
final_preprocessor = get_fe_preprocessor()
final_clf = XGBClassifier(**cand_b_params)
final_pipeline = Pipeline([
    ("preprocessor", final_preprocessor),
    ("classifier", final_clf)
])
final_pipeline.fit(X_dev_fe, y_dev)

# Verify transformed feature names
preproc = final_pipeline.named_steps["preprocessor"]
cat_encoder = preproc.named_transformers_["cat"].named_steps["ohe"]
cat_feature_names = list(cat_encoder.get_feature_names_out(CAT_COLS))
post_ohe_feature_names = ALL_NUM_COLS_V2 + cat_feature_names

print(f"Post-OHE feature count: {len(post_ohe_feature_names)} features.")

# 7. Extract Feature Importances
importances = final_clf.feature_importances_
feature_importance_dict = {
    fname: round(float(imp), 6)
    for fname, imp in sorted(zip(post_ohe_feature_names, importances), key=lambda x: x[1], reverse=True)
}
print(f"Top 5 Most Important Features in Candidate B (+FE):")
for f, imp in list(feature_importance_dict.items())[:5]:
    print(f"  - {f}: {imp:.4f}")

# 8. Fit TreeSHAP Explainer with Adapter
print("\nFitting TreeSHAP explainer...")
explainer = shap.TreeExplainer(final_clf)
adapter = TreeExplainerAdapter(final_clf, feature_names=post_ohe_feature_names)

# Verify single customer explanation
x_trans_sample = preproc.transform(X_dev_fe.iloc[:1])
sv = adapter.shap_values(x_trans_sample)
assert sv.shape == (1, len(post_ohe_feature_names)), f"SHAP shape mismatch: {sv.shape}"
print(f"SHAP explanation verified for single customer: 1D attribution shape {sv[0].shape}")

# 9. Save Artifacts to artifacts/candidate_xgb_fe/
print(f"\nSerializing artifacts to {OUTPUT_DIR}...")
joblib.dump(final_pipeline, OUTPUT_DIR / "churn_pipeline.joblib")
joblib.dump(explainer, OUTPUT_DIR / "shap_explainer.joblib")
joblib.dump(adapter, OUTPUT_DIR / "shap_adapter.joblib")

with open(OUTPUT_DIR / "feature_order.json", "w") as f:
    json.dump(post_ohe_feature_names, f, indent=2)

with open(OUTPUT_DIR / "feature_importance.json", "w") as f:
    json.dump(feature_importance_dict, f, indent=2)

schema = {
    "dataset_name": "LumaWear E-Commerce (Phase 2 Engineered)",
    "numeric_cols": ALL_NUM_COLS_V2,
    "categorical_cols": CAT_COLS,
    "target": "churn",
    "feature_count_raw": len(ALL_FEATURES_V2),
    "feature_count_post_ohe": len(post_ohe_feature_names),
    "engineered_features": ENGINEERED_FEATURE_NAMES,
    "raw_features_base": RAW_FEATURES
}
with open(OUTPUT_DIR / "schema.json", "w") as f:
    json.dump(schema, f, indent=2)

cm_oof = confusion_matrix(y_dev, (oof_fe >= 0.50).astype(int))
cm_selected = confusion_matrix(y_dev, (oof_fe >= best_threshold).astype(int))
model_metadata = {
    "model_name": "candidate_xgb_fe",
    "model_version": "3.1.0-candidate-fe-groupcv",
    "model_architecture": "XGBoost Classifier (+8 Engineered Features) + TreeSHAP",
    "training_date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "dev_rows": len(X_dev_fe),
    "dev_customers": int(groups_dev.nunique()),
    "dev_churn_rate_pct": round(float(y_dev.mean() * 100), 2),
    "n_features_raw": len(ALL_FEATURES_V2),
    "n_features_post_ohe": len(post_ohe_feature_names),
    "group_cv_roc_auc_mean": round(float(np.mean(auc_fe)), 4),
    "group_cv_roc_auc_std": round(float(np.std(auc_fe)), 4),
    "group_cv_pr_auc_mean": round(float(np.mean(pr_fe)), 4),
    "group_cv_f1_mean": round(float(np.mean(f1_fe)), 4),
    "group_cv_brier_mean": round(float(np.mean([m['brier'] for m in metrics_fe])), 4),
    "classification_threshold": best_threshold,
    "threshold_selection": "maximum F1 on development-only StratifiedGroupKFold out-of-fold predictions",
    "threshold_metrics_oof": {
        "accuracy": float(accuracy_score(y_dev, (oof_fe >= best_threshold).astype(int))),
        "precision": float(precision_score(y_dev, (oof_fe >= best_threshold).astype(int), zero_division=0)),
        "recall": float(recall_score(y_dev, (oof_fe >= best_threshold).astype(int))),
        "f1": best_threshold_f1,
        "confusion_matrix": {
            "tn": int(cm_selected[0, 0]),
            "fp": int(cm_selected[0, 1]),
            "fn": int(cm_selected[1, 0]),
            "tp": int(cm_selected[1, 1]),
        },
    },
    "threshold_analysis_oof": threshold_curve,
    "evaluation_status": "grouped_cross_validation_only; historical holdout is not claimed as independent",
    "baseline_comparison_raw": {
        "raw_group_cv_roc_auc": round(float(np.mean(auc_raw)), 4),
        "raw_group_cv_pr_auc": round(float(np.mean(pr_raw)), 4),
        "raw_group_cv_f1": round(float(np.mean(f1_raw)), 4),
        "delta_roc_auc": round(float(delta_auc), 4),
        "delta_pr_auc": round(float(np.mean(pr_fe) - np.mean(pr_raw)), 4)
    },
    "confusion_matrix_oof": {
        "tn": int(cm_oof[0, 0]),
        "fp": int(cm_oof[0, 1]),
        "fn": int(cm_oof[1, 0]),
        "tp": int(cm_oof[1, 1])
    },
    "xgb_params": cand_b_params,
    "cv_folds": metrics_fe
}

with open(OUTPUT_DIR / "model_metadata.json", "w") as f:
    json.dump(model_metadata, f, indent=2)

print("\n" + "=" * 80)
print(f"CANDIDATE B (+FE) TRAINING COMPLETE. Artifacts stored in: {OUTPUT_DIR}")
print("Active production model remains: artifacts/2b2147fd4057/")
print("=" * 80)
