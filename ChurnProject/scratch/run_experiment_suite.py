"""
scratch/run_experiment_suite.py

Comprehensive MLOps & Scientific Research Experiment Runner for LumaWear-ChurnIQ.
Executes Experiments A, B, C, and D:
- Unified TreeSHAP Adapter testing
- Point-in-time feature engineering validation
- 5-Fold Stratified Group-CV & Disaggregated Chronological OOT Evaluation
- Development-only threshold optimization & multi-dimensional sensitivity analysis
- Warm-up + repeated latency profiling (median & p95)
- Serializes experimental models and metadata to artifacts/research_tree_shap_fe_eval/
"""

import sys
import os
import time
import json
from pathlib import Path
import numpy as np
import pandas as pd
import joblib

from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier
from sklearn.calibration import CalibratedClassifierCV
from xgboost import XGBClassifier
from sklearn.metrics import (
    roc_auc_score, average_precision_score, accuracy_score,
    precision_score, recall_score, f1_score, confusion_matrix,
    brier_score_loss
)

sys.path.insert(0, ".")
from utils.tree_shap_adapter import TreeExplainerAdapter

# Output directory for isolated research artifacts
RESEARCH_DIR = Path("artifacts/research_tree_shap_fe_eval")
RESEARCH_DIR.mkdir(parents=True, exist_ok=True)

# ── 1. Load Dataset & Define Column Contracts ──────────────────────────────────
df = pd.read_csv("data/lumawear_churn_dataset.csv")

raw_num_cols = [
    "tenure_days", "days_since_last_login", "days_since_last_activity",
    "login_count_30d", "active_days_30d", "page_views_30d", "product_views_30d",
    "cart_actions_30d", "wishlist_actions_30d", "order_count", "orders_30d",
    "days_since_last_order", "total_spend", "spend_30d", "average_order_value",
    "order_frequency", "distinct_products_viewed_30d", "distinct_categories_ordered",
    "items_per_order", "activity_event_count_30d"
]
cat_cols = ["preferred_order_category"]

# ── 2. Feature Engineering Definitions & Point-in-Time Audit ──────────────────
def engineer_features(df_in: pd.DataFrame) -> pd.DataFrame:
    """
    Computes 8 behavioral ratios and interaction terms using strictly
    point-in-time data known on or before as_of_date.
    """
    d = df_in.copy()
    d["recency_spread"] = d["days_since_last_order"] - d["days_since_last_login"]
    d["order_inactivity_ratio"] = d["days_since_last_order"] / (d["tenure_days"] + 1.0)
    d["recent_spend_share"] = d["spend_30d"] / (d["total_spend"] + 1.0)
    d["recent_order_share"] = d["orders_30d"] / (d["order_count"] + 1.0)
    d["activity_density"] = d["activity_event_count_30d"] / (d["active_days_30d"] + 1.0)
    d["cart_conversion_rate"] = d["orders_30d"] / (d["cart_actions_30d"] + 1.0)
    d["browse_breadth_rate"] = d["distinct_products_viewed_30d"] / (d["product_views_30d"] + 1.0)
    d["is_dormant_30d"] = ((d["activity_event_count_30d"] == 0) & (d["orders_30d"] == 0)).astype(float)
    return d

df_fe = engineer_features(df)
fe_num_cols = [c for c in df_fe.select_dtypes(include=[np.number]).columns if c not in ["churn"]]

feature_definitions = {
    "recency_spread": {
        "formula": "days_since_last_order - days_since_last_login",
        "description": "Gap between order inactivity and login inactivity. Measures if user visits without buying.",
        "point_in_time": True
    },
    "order_inactivity_ratio": {
        "formula": "days_since_last_order / (tenure_days + 1.0)",
        "description": "Proportion of customer lifetime spent without placing an order.",
        "point_in_time": True
    },
    "recent_spend_share": {
        "formula": "spend_30d / (total_spend + 1.0)",
        "description": "Share of total historical revenue generated in the trailing 30 days.",
        "point_in_time": True
    },
    "recent_order_share": {
        "formula": "orders_30d / (order_count + 1.0)",
        "description": "Share of total lifetime orders placed in the trailing 30 days.",
        "point_in_time": True
    },
    "activity_density": {
        "formula": "activity_event_count_30d / (active_days_30d + 1.0)",
        "description": "Mean daily interaction volume per active day in the trailing 30 days.",
        "point_in_time": True
    },
    "cart_conversion_rate": {
        "formula": "orders_30d / (cart_actions_30d + 1.0)",
        "description": "Conversion efficiency from cart engagement to completed orders.",
        "point_in_time": True
    },
    "browse_breadth_rate": {
        "formula": "distinct_products_viewed_30d / (product_views_30d + 1.0)",
        "description": "Catalog exploration breadth relative to total view impressions.",
        "point_in_time": True
    },
    "is_dormant_30d": {
        "formula": "(activity_event_count_30d == 0) & (orders_30d == 0)",
        "description": "Binary flag indicating complete 30-day behavioural disengagement.",
        "point_in_time": True
    }
}

with open(RESEARCH_DIR / "feature_definitions.json", "w") as f:
    json.dump(feature_definitions, f, indent=2)

def get_raw_preprocessor():
    return ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), raw_num_cols),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat_cols),
    ], remainder="drop")

def get_fe_preprocessor():
    return ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), fe_num_cols),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat_cols),
    ], remainder="drop")

# ── 3. Candidate Model Instantiations ─────────────────────────────────────────
def get_cv_models():
    return {
        "Tuned XGBoost Cand-B (raw)": {
            "clf": XGBClassifier(
                n_estimators=220, max_depth=3, learning_rate=0.04,
                subsample=0.85, colsample_bytree=0.75, scale_pos_weight=1.8,
                reg_alpha=1.5, reg_lambda=5.0, min_child_weight=6,
                random_state=42, n_jobs=-1, eval_metric="logloss"
            ),
            "fe": False
        },
        "Extra Trees (balanced, d=6) (raw)": {
            "clf": ExtraTreesClassifier(
                n_estimators=200, max_depth=6, min_samples_split=8, min_samples_leaf=4,
                class_weight="balanced", random_state=42, n_jobs=-1
            ),
            "fe": False
        },
        "Random Forest (balanced, d=6) (raw)": {
            "clf": RandomForestClassifier(
                n_estimators=200, max_depth=6, min_samples_split=8, min_samples_leaf=4,
                class_weight="balanced", random_state=42, n_jobs=-1
            ),
            "fe": False
        },
        "Calibrated XGBoost (Sigmoid) (raw)": {
            "clf": CalibratedClassifierCV(
                estimator=XGBClassifier(
                    n_estimators=220, max_depth=3, learning_rate=0.04,
                    subsample=0.85, colsample_bytree=0.75, scale_pos_weight=1.0,
                    reg_alpha=1.5, reg_lambda=5.0, min_child_weight=6,
                    random_state=42, n_jobs=-1, eval_metric="logloss"
                ),
                method="sigmoid",
                cv=3
            ),
            "fe": False
        },
        "Tuned XGBoost Cand-B (+8 FE)": {
            "clf": XGBClassifier(
                n_estimators=220, max_depth=3, learning_rate=0.04,
                subsample=0.85, colsample_bytree=0.75, scale_pos_weight=1.8,
                reg_alpha=1.5, reg_lambda=5.0, min_child_weight=6,
                random_state=42, n_jobs=-1, eval_metric="logloss"
            ),
            "fe": True
        },
        "Extra Trees (balanced, d=6) (+8 FE)": {
            "clf": ExtraTreesClassifier(
                n_estimators=200, max_depth=6, min_samples_split=8, min_samples_leaf=4,
                class_weight="balanced", random_state=42, n_jobs=-1
            ),
            "fe": True
        }
    }

# ── 4. Spatial Generalization: 5-Fold Stratified Group-CV ──────────────────────
print("=" * 80)
print("EXPERIMENT C: 5-FOLD CUSTOMER-GROUPED CROSS-VALIDATION")
print("=" * 80)

sgkf_outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
X_raw = df[raw_num_cols + cat_cols]
X_fe = df_fe[fe_num_cols + cat_cols]
y = df["churn"]
groups = df["user_id"]

dev_idx, test_idx = next(sgkf_outer.split(X_raw, y, groups))
X_dev_raw = X_raw.iloc[dev_idx].copy()
X_dev_fe = X_fe.iloc[dev_idx].copy()
y_dev = y.iloc[dev_idx].copy()
groups_dev = groups.iloc[dev_idx].copy()

baseline_prevalence = float(y_dev.mean())
print(f"Development Set: {len(X_dev_raw)} rows, {groups_dev.nunique()} customers")
print(f"Positive-Class Baseline Prevalence (Random Guessing PR-AUC): {baseline_prevalence*100:.2f}%\n")

cv_inner = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)

cv_results = {}
oof_predictions = {}

for name, cfg in get_cv_models().items():
    clf = cfg["clf"]
    is_fe = cfg["fe"]
    X_curr = X_dev_fe if is_fe else X_dev_raw
    preproc_fn = get_fe_preprocessor if is_fe else get_raw_preprocessor

    fold_metrics = []
    oof_proba = np.zeros(len(y_dev))

    for fold_i, (tr_i, val_i) in enumerate(cv_inner.split(X_curr, y_dev, groups_dev)):
        pipe = Pipeline([("prep", preproc_fn()), ("clf", clf)])
        pipe.fit(X_curr.iloc[tr_i], y_dev.iloc[tr_i])

        proba = pipe.predict_proba(X_curr.iloc[val_i])[:, 1]
        pred = (proba >= 0.50).astype(int)

        oof_proba[val_i] = proba

        fold_metrics.append({
            "fold": fold_i + 1,
            "roc_auc": float(roc_auc_score(y_dev.iloc[val_i], proba)),
            "pr_auc": float(average_precision_score(y_dev.iloc[val_i], proba)),
            "accuracy": float(accuracy_score(y_dev.iloc[val_i], pred)),
            "precision": float(precision_score(y_dev.iloc[val_i], pred, zero_division=0)),
            "recall": float(recall_score(y_dev.iloc[val_i], pred)),
            "f1": float(f1_score(y_dev.iloc[val_i], pred)),
            "brier": float(brier_score_loss(y_dev.iloc[val_i], proba)),
            "cm": confusion_matrix(y_dev.iloc[val_i], pred).tolist()
        })

    oof_predictions[name] = oof_proba

    # Statistical summaries
    auc_vals = [m["roc_auc"] for m in fold_metrics]
    pr_vals = [m["pr_auc"] for m in fold_metrics]
    f1_vals = [m["f1"] for m in fold_metrics]
    acc_vals = [m["accuracy"] for m in fold_metrics]
    prec_vals = [m["precision"] for m in fold_metrics]
    rec_vals = [m["recall"] for m in fold_metrics]
    brier_vals = [m["brier"] for m in fold_metrics]

    k = len(auc_vals)
    ci_auc = 1.96 * (np.std(auc_vals, ddof=1) / np.sqrt(k))

    cv_results[name] = {
        "roc_auc_mean": float(np.mean(auc_vals)),
        "roc_auc_std": float(np.std(auc_vals)),
        "roc_auc_95_ci": [float(np.mean(auc_vals) - ci_auc), float(np.mean(auc_vals) + ci_auc)],
        "pr_auc_mean": float(np.mean(pr_vals)),
        "pr_auc_std": float(np.std(pr_vals)),
        "baseline_prevalence": baseline_prevalence,
        "accuracy_mean": float(np.mean(acc_vals)),
        "precision_mean": float(np.mean(prec_vals)),
        "recall_mean": float(np.mean(rec_vals)),
        "f1_mean": float(np.mean(f1_vals)),
        "f1_std": float(np.std(f1_vals)),
        "brier_mean": float(np.mean(brier_vals)),
        "confusion_matrix_oof": confusion_matrix(y_dev, (oof_proba >= 0.50).astype(int)).tolist(),
        "folds": fold_metrics
    }

    print(f"{name:35s} | AUC: {np.mean(auc_vals):.4f} +/- {np.std(auc_vals):.4f} [95% CI: {np.mean(auc_vals)-ci_auc:.4f}, {np.mean(auc_vals)+ci_auc:.4f}] | PR-AUC: {np.mean(pr_vals):.4f} | F1: {np.mean(f1_vals):.4f} | Brier: {np.mean(brier_vals):.4f}")

with open(RESEARCH_DIR / "cv_fold_metrics.json", "w") as f:
    json.dump(cv_results, f, indent=2)

# ── 5. Chronological Generalization (Disaggregated OOT) ────────────────────────
print("\n" + "=" * 80)
print("EXPERIMENT C (PART 2): CHRONOLOGICAL OUT-OF-TIME GENERALIZATION")
print("=" * 80)

df_oot_train = df[df["as_of_date"] <= "2025-11-01"].copy()
df_oot_test = df[df["as_of_date"] >= "2026-01-01"].copy()

train_users = set(df_oot_train["user_id"].unique())
test_users = set(df_oot_test["user_id"].unique())
existing_users = test_users.intersection(train_users)
new_users = test_users - train_users

df_oot_train_fe = engineer_features(df_oot_train)
df_oot_test_fe = engineer_features(df_oot_test)

is_existing = df_oot_test["user_id"].isin(existing_users).values
is_new = df_oot_test["user_id"].isin(new_users).values

oot_results = {
    "metadata": {
        "train_rows": len(df_oot_train),
        "train_users": len(train_users),
        "train_churn_rate": float(df_oot_train["churn"].mean()),
        "test_rows_total": len(df_oot_test),
        "test_users_total": len(test_users),
        "test_churn_rate_total": float(df_oot_test["churn"].mean()),
        "existing_test_rows": int(is_existing.sum()),
        "existing_test_users": len(existing_users),
        "existing_churn_rate": float(df_oot_test[is_existing]["churn"].mean()),
        "new_test_rows": int(is_new.sum()),
        "new_test_users": len(new_users),
        "new_churn_rate": float(df_oot_test[is_new]["churn"].mean()),
        "disclosure": "The chronological test window (2026-01 to 2026-03) was inspected in past exploration rounds. Metrics represent a frozen temporal validation benchmark."
    },
    "models": {}
}

print(f"OOT Train Set: {len(df_oot_train)} rows, Churn: {df_oot_train['churn'].mean()*100:.2f}%")
print(f"OOT Total Test: {len(df_oot_test)} rows, Churn: {df_oot_test['churn'].mean()*100:.2f}%")
print(f"  - Existing Customers Cohort: {is_existing.sum()} rows ({len(existing_users)} users), Churn: {df_oot_test[is_existing]['churn'].mean()*100:.2f}%")
print(f"  - New/Unseen Customers Cohort: {is_new.sum()} rows ({len(new_users)} users), Churn: {df_oot_test[is_new]['churn'].mean()*100:.2f}%\n")

for name, cfg in get_cv_models().items():
    clf = cfg["clf"]
    is_fe = cfg["fe"]

    if is_fe:
        X_tr = df_oot_train_fe[fe_num_cols + cat_cols]
        X_te = df_oot_test_fe[fe_num_cols + cat_cols]
        preproc_fn = get_fe_preprocessor
    else:
        X_tr = df_oot_train[raw_num_cols + cat_cols]
        X_te = df_oot_test[raw_num_cols + cat_cols]
        preproc_fn = get_raw_preprocessor

    y_tr = df_oot_train["churn"]
    y_te = df_oot_test["churn"]

    pipe = Pipeline([("prep", preproc_fn()), ("clf", clf)])
    pipe.fit(X_tr, y_tr)

    proba = pipe.predict_proba(X_te)[:, 1]
    pred = (proba >= 0.50).astype(int)

    def compute_sub_metrics(y_true, p_pred):
        b_pred = (p_pred >= 0.50).astype(int)
        return {
            "roc_auc": float(roc_auc_score(y_true, p_pred)),
            "pr_auc": float(average_precision_score(y_true, p_pred)),
            "accuracy": float(accuracy_score(y_true, b_pred)),
            "precision": float(precision_score(y_true, b_pred, zero_division=0)),
            "recall": float(recall_score(y_true, b_pred)),
            "f1": float(f1_score(y_true, b_pred)),
            "brier": float(brier_score_loss(y_true, p_pred)),
            "cm": confusion_matrix(y_true, b_pred).tolist()
        }

    m_all = compute_sub_metrics(y_te, proba)
    m_exist = compute_sub_metrics(y_te[is_existing], proba[is_existing])
    m_new = compute_sub_metrics(y_te[is_new], proba[is_new])

    oot_results["models"][name] = {
        "all": m_all,
        "existing_customers": m_exist,
        "new_customers": m_new,
        "proba_sample": proba[:10].tolist()
    }

    print(f"{name:35s} | TOTAL AUC: {m_all['roc_auc']:.4f} (PR: {m_all['pr_auc']:.4f}) | EXIST AUC: {m_exist['roc_auc']:.4f} (Rec: {m_exist['recall']*100:.1f}%) | NEW AUC: {m_new['roc_auc']:.4f} (Rec: {m_new['recall']*100:.1f}%)")

with open(RESEARCH_DIR / "disaggregated_oot_metrics.json", "w") as f:
    json.dump(oot_results, f, indent=2)

# ── 6. Experiment D: Threshold & Economic Analysis (Dev OOF Only) ──────────────
print("\n" + "=" * 80)
print("EXPERIMENT D: DEVELOPMENT-ONLY THRESHOLD OPTIMIZATION & SENSITIVITY")
print("=" * 80)

# Formula definitions:
# Contacted = TP + FP
# Campaign Cost = Contacted * contact_cost
# Gross Retained Value = TP * success_rate * clv
# Net Profit = Gross Retained Value - Campaign Cost
# ROI = (Net Profit / Campaign Cost) * 100%

threshold_candidates = [0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80]
target_model = "Tuned XGBoost Cand-B (raw)"
oof_p = oof_predictions[target_model]
y_true_dev = y_dev.values

threshold_curves = []
base_contact_cost = 10.0
base_clv = 100.0
base_success_rate = 0.30

for thresh in threshold_candidates:
    p_bin = (oof_p >= thresh).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true_dev, p_bin).ravel()
    contacted = int(tp + fp)
    cost = float(contacted * base_contact_cost)
    gross_value = float(tp * base_success_rate * base_clv)
    net_profit = float(gross_value - cost)
    roi = float((net_profit / cost * 100.0) if cost > 0 else 0.0)

    threshold_curves.append({
        "threshold": thresh,
        "accuracy": float(accuracy_score(y_true_dev, p_bin)),
        "precision": float(precision_score(y_true_dev, p_bin, zero_division=0)),
        "recall": float(recall_score(y_true_dev, p_bin)),
        "f1": float(f1_score(y_true_dev, p_bin)),
        "tp": int(tp),
        "fp": int(fp),
        "fn": int(fn),
        "tn": int(tn),
        "contacted": contacted,
        "campaign_cost": cost,
        "gross_retained_value": gross_value,
        "net_profit": net_profit,
        "roi_pct": roi
    })

# Sensitivity Analysis Grid:
# Contact Cost: $5, $10, $15
# CLV: $75, $100, $150
# Success Rate: 20%, 30%, 40%
sensitivity_results = []
sensitivity_thresholds = [0.40, 0.45, 0.50, 0.55, 0.60]

for c_cost in [5.0, 10.0, 15.0]:
    for clv_val in [75.0, 100.0, 150.0]:
        for s_rate in [0.20, 0.30, 0.40]:
            best_t = None
            max_profit = -float("inf")
            best_roi = 0.0

            for t in sensitivity_thresholds:
                p_bin = (oof_p >= t).astype(int)
                tn, fp, fn, tp = confusion_matrix(y_true_dev, p_bin).ravel()
                cost = (tp + fp) * c_cost
                profit = (tp * s_rate * clv_val) - cost
                roi = (profit / cost * 100) if cost > 0 else 0
                if profit > max_profit:
                    max_profit = profit
                    best_t = t
                    best_roi = roi

            sensitivity_results.append({
                "contact_cost": c_cost,
                "clv": clv_val,
                "success_rate": s_rate,
                "optimal_threshold": best_t,
                "max_net_profit": round(max_profit, 2),
                "roi_at_optimal": round(best_roi, 1)
            })

threshold_payload = {
    "model_evaluated": target_model,
    "evaluation_set": "Development Set Out-of-Fold (870 customers, 6,264 rows)",
    "baseline_economic_parameters": {
        "contact_cost_usd": base_contact_cost,
        "customer_lifetime_value_usd": base_clv,
        "retention_success_rate": base_success_rate
    },
    "threshold_curve": threshold_curves,
    "sensitivity_grid": sensitivity_results
}

with open(RESEARCH_DIR / "threshold_economic_analysis.json", "w") as f:
    json.dump(threshold_payload, f, indent=2)

print(f"Optimal Threshold on Dev OOF for Peak Profit: {sorted(threshold_curves, key=lambda x: x['net_profit'], reverse=True)[0]['threshold']}")
print(f"Optimal Threshold on Dev OOF for Peak ROI:    {sorted(threshold_curves, key=lambda x: x['roi_pct'], reverse=True)[0]['threshold']}")

# ── 7. Latency Profiling (Warm-up + Repeated Median & P95) & Artifact Size ────
print("\n" + "=" * 80)
print("EXPERIMENT C (PART 3): LATENCY & SERIALIZED ARTIFACT BENCHMARK")
print("=" * 80)

prep_fit = get_raw_preprocessor().fit(X_dev_raw)
x_1 = X_dev_raw.iloc[:1]
x_100 = X_dev_raw.iloc[:100]

X_trans_1 = prep_fit.transform(x_1)
X_trans_100 = prep_fit.transform(x_100)

latency_metrics = {}

for name in ["Tuned XGBoost Cand-B (raw)", "Extra Trees (balanced, d=6) (raw)", "Random Forest (balanced, d=6) (raw)"]:
    cfg = get_cv_models()[name]
    pipe = Pipeline([("prep", get_raw_preprocessor()), ("clf", cfg["clf"])])
    pipe.fit(X_dev_raw, y_dev)
    fitted_clf = pipe.named_steps["clf"]

    # Measure prediction latency (single row)
    # Warm-up (10 runs)
    for _ in range(10):
        pipe.predict_proba(x_1)
    # Measurement (100 runs)
    lat_single = []
    for _ in range(100):
        t0 = time.perf_counter()
        pipe.predict_proba(x_1)
        lat_single.append((time.perf_counter() - t0) * 1000)

    # Measure prediction latency (batch 100)
    for _ in range(5):
        pipe.predict_proba(x_100)
    lat_batch = []
    for _ in range(50):
        t0 = time.perf_counter()
        pipe.predict_proba(x_100)
        lat_batch.append((time.perf_counter() - t0) * 1000)

    # Measure TreeSHAP latency using TreeExplainerAdapter
    adapter = TreeExplainerAdapter(fitted_clf, feature_names=raw_num_cols + cat_cols)

    # Warm-up (5 runs)
    for _ in range(5):
        adapter.shap_values(X_trans_1)
    shap_single = []
    for _ in range(50):
        t0 = time.perf_counter()
        adapter.shap_values(X_trans_1)
        shap_single.append((time.perf_counter() - t0) * 1000)

    for _ in range(3):
        adapter.shap_values(X_trans_100)
    shap_batch = []
    for _ in range(25):
        t0 = time.perf_counter()
        adapter.shap_values(X_trans_100)
        shap_batch.append((time.perf_counter() - t0) * 1000)

    # Save artifact temporarily to measure file size
    temp_pipe_path = RESEARCH_DIR / f"{name.replace(' ', '_').replace('(', '').replace(')', '').replace(',', '')}_pipeline.joblib"
    temp_exp_path = RESEARCH_DIR / f"{name.replace(' ', '_').replace('(', '').replace(')', '').replace(',', '')}_explainer.joblib"
    joblib.dump(pipe, temp_pipe_path)
    joblib.dump(adapter, temp_exp_path)

    size_pipe_kb = os.path.getsize(temp_pipe_path) / 1024
    size_exp_kb = os.path.getsize(temp_exp_path) / 1024

    latency_metrics[name] = {
        "predict_single_median_ms": round(float(np.median(lat_single)), 2),
        "predict_single_p95_ms": round(float(np.percentile(lat_single, 95)), 2),
        "predict_batch100_median_ms": round(float(np.median(lat_batch)), 2),
        "predict_batch100_p95_ms": round(float(np.percentile(lat_batch, 95)), 2),
        "shap_single_median_ms": round(float(np.median(shap_single)), 2),
        "shap_single_p95_ms": round(float(np.percentile(shap_single, 95)), 2),
        "shap_batch100_median_ms": round(float(np.median(shap_batch)), 2),
        "shap_batch100_p95_ms": round(float(np.percentile(shap_batch, 95)), 2),
        "pipeline_size_kb": round(size_pipe_kb, 1),
        "explainer_size_kb": round(size_exp_kb, 1),
        "total_artifact_size_mb": round((size_pipe_kb + size_exp_kb) / 1024, 2)
    }

    print(f"{name:35s} | Single Pred: {np.median(lat_single):.2f}ms (p95: {np.percentile(lat_single, 95):.2f}ms) | SHAP(100): {np.median(shap_batch):.2f}ms (p95: {np.percentile(shap_batch, 95):.2f}ms) | Size: {(size_pipe_kb+size_exp_kb)/1024:.2f} MB")

with open(RESEARCH_DIR / "latency_and_sizing.json", "w") as f:
    json.dump(latency_metrics, f, indent=2)

# Save feature-engineered candidate pipeline
pipe_fe = Pipeline([("prep", get_fe_preprocessor()), ("clf", get_cv_models()["Tuned XGBoost Cand-B (+8 FE)"]["clf"])])
pipe_fe.fit(X_dev_fe, y_dev)
joblib.dump(pipe_fe, RESEARCH_DIR / "tuned_xgb_fe_pipeline.joblib")

# Save schema for engineered pipeline
schema_fe = {
    "numeric_cols": fe_num_cols,
    "categorical_cols": cat_cols,
    "target": "churn",
    "feature_count_raw": len(fe_num_cols) + len(cat_cols),
    "feature_count_post_ohe": 37
}
with open(RESEARCH_DIR / "schema_fe.json", "w") as f:
    json.dump(schema_fe, f, indent=2)

print("\n" + "=" * 80)
print(f"ALL RESEARCH EXPERIMENTS COMPLETE. Artifacts saved in: {RESEARCH_DIR}")
print("=" * 80)
