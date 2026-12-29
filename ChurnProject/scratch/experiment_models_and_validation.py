import sys
sys.path.insert(0, ".")

import time
import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier
from sklearn.calibration import CalibratedClassifierCV
from xgboost import XGBClassifier
from sklearn.metrics import (
    roc_auc_score, average_precision_score, accuracy_score,
    precision_score, recall_score, f1_score, confusion_matrix,
    brier_score_loss
)

df = pd.read_csv("data/lumawear_churn_dataset.csv")

num_cols = [
    "tenure_days", "days_since_last_login", "days_since_last_activity",
    "login_count_30d", "active_days_30d", "page_views_30d", "product_views_30d",
    "cart_actions_30d", "wishlist_actions_30d", "order_count", "orders_30d",
    "days_since_last_order", "total_spend", "spend_30d", "average_order_value",
    "order_frequency", "distinct_products_viewed_30d", "distinct_categories_ordered",
    "items_per_order", "activity_event_count_30d"
]
cat_cols = ["preferred_order_category"]

X = df[num_cols + cat_cols]
y = df["churn"]
groups = df["user_id"]

# Outer holdout split to isolate dev cohort (870 customers, 6,264 rows)
sgkf_outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
dev_idx, test_idx = next(sgkf_outer.split(X, y, groups))

X_dev, y_dev, groups_dev = X.iloc[dev_idx].copy(), y.iloc[dev_idx].copy(), groups.iloc[dev_idx].copy()
df_dev = df.iloc[dev_idx].copy()

def get_preprocessor():
    return ColumnTransformer(
        transformers=[
            ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), num_cols),
            ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat_cols),
        ],
        remainder="drop"
    )

# ── 1. Define Model Suite ──────────────────────────────────────────────────────
models = {
    "1. Logistic Regression (balanced)": LogisticRegression(
        max_iter=1000, class_weight="balanced", random_state=42
    ),
    "2. Logistic Regression (standard)": LogisticRegression(
        max_iter=1000, class_weight=None, random_state=42
    ),
    "3. Random Forest (balanced, depth=6)": RandomForestClassifier(
        n_estimators=200, max_depth=6, min_samples_split=8, min_samples_leaf=4,
        class_weight="balanced", random_state=42, n_jobs=-1
    ),
    "4. Extra Trees (balanced, depth=6)": ExtraTreesClassifier(
        n_estimators=200, max_depth=6, min_samples_split=8, min_samples_leaf=4,
        class_weight="balanced", random_state=42, n_jobs=-1
    ),
    "5. Baseline XGBoost (depth=4, weight=2.26)": XGBClassifier(
        n_estimators=180, max_depth=4, learning_rate=0.05,
        subsample=0.8, colsample_bytree=0.8, scale_pos_weight=2.2654,
        reg_alpha=1.0, reg_lambda=3.0, min_child_weight=5,
        random_state=42, n_jobs=-1, eval_metric="logloss"
    ),
    "6. Tuned XGBoost Cand-B (depth=3, weight=1.8)": XGBClassifier(
        n_estimators=220, max_depth=3, learning_rate=0.04,
        subsample=0.85, colsample_bytree=0.75, scale_pos_weight=1.8,
        reg_alpha=1.5, reg_lambda=5.0, min_child_weight=6,
        random_state=42, n_jobs=-1, eval_metric="logloss"
    ),
    "7. Tuned XGBoost Cand-C (depth=3, weight=1.5)": XGBClassifier(
        n_estimators=220, max_depth=3, learning_rate=0.04,
        subsample=0.85, colsample_bytree=0.75, scale_pos_weight=1.5,
        reg_alpha=1.5, reg_lambda=5.0, min_child_weight=6,
        random_state=42, n_jobs=-1, eval_metric="logloss"
    ),
    "8. Calibrated XGBoost (Sigmoid)": CalibratedClassifierCV(
        estimator=XGBClassifier(
            n_estimators=220, max_depth=3, learning_rate=0.04,
            subsample=0.85, colsample_bytree=0.75, scale_pos_weight=1.0,
            reg_alpha=1.5, reg_lambda=5.0, min_child_weight=6,
            random_state=42, n_jobs=-1, eval_metric="logloss"
        ),
        method="sigmoid",
        cv=3
    )
}

# ── 2. Run 5-Fold Stratified Group CV on Dev Set ──────────────────────────────
print("=" * 80)
print(" EXPERIMENT 1: 5-FOLD CUSTOMER-GROUPED CROSS-VALIDATION ON DEV SET")
print(f" Cohort: {len(X_dev)} rows, {groups_dev.nunique()} customers, churn rate: {y_dev.mean()*100:.2f}%")
print("=" * 80)

cv_inner = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)

results_summary = []
oof_dict = {}

for name, clf in models.items():
    auc_folds, pr_auc_folds, acc_folds, prec_folds, rec_folds, f1_folds, brier_folds = [], [], [], [], [], [], []
    oof_probas = np.zeros(len(y_dev))
    oof_preds = np.zeros(len(y_dev))
    t0 = time.time()
    
    for fold, (train_i, val_i) in enumerate(cv_inner.split(X_dev, y_dev, groups_dev)):
        pipe = Pipeline([("prep", get_preprocessor()), ("clf", clf)])
        pipe.fit(X_dev.iloc[train_i], y_dev.iloc[train_i])
        
        proba = pipe.predict_proba(X_dev.iloc[val_i])[:, 1]
        pred = (proba >= 0.50).astype(int)
        
        auc_folds.append(roc_auc_score(y_dev.iloc[val_i], proba))
        pr_auc_folds.append(average_precision_score(y_dev.iloc[val_i], proba))
        acc_folds.append(accuracy_score(y_dev.iloc[val_i], pred))
        prec_folds.append(precision_score(y_dev.iloc[val_i], pred))
        rec_folds.append(recall_score(y_dev.iloc[val_i], pred))
        f1_folds.append(f1_score(y_dev.iloc[val_i], pred))
        brier_folds.append(brier_score_loss(y_dev.iloc[val_i], proba))
        
        oof_probas[val_i] = proba
        oof_preds[val_i] = pred
        
    duration = time.time() - t0
    oof_dict[name] = {"probas": oof_probas, "preds": oof_preds}
    
    # 95% Confidence interval = mean +/- 1.96 * (std / sqrt(k))
    k = len(auc_folds)
    ci_auc = 1.96 * (np.std(auc_folds, ddof=1) / np.sqrt(k))
    
    cm = confusion_matrix(y_dev, oof_preds)
    
    results_summary.append({
        "Model": name,
        "ROC-AUC": f"{np.mean(auc_folds):.4f} +/- {np.std(auc_folds):.4f}",
        "ROC-AUC 95% CI": f"[{np.mean(auc_folds)-ci_auc:.4f}, {np.mean(auc_folds)+ci_auc:.4f}]",
        "PR-AUC": f"{np.mean(pr_auc_folds):.4f} +/- {np.std(pr_auc_folds):.4f}",
        "Accuracy": f"{np.mean(acc_folds)*100:.2f}%",
        "Precision": f"{np.mean(prec_folds)*100:.2f}%",
        "Recall": f"{np.mean(rec_folds)*100:.2f}%",
        "F1": f"{np.mean(f1_folds):.4f} +/- {np.std(f1_folds):.4f}",
        "Brier Score": f"{np.mean(brier_folds):.4f}",
        "OOF Confusion Matrix (TN,FP,FN,TP)": f"({cm[0,0]},{cm[0,1]},{cm[1,0]},{cm[1,1]})",
        "Time (s)": f"{duration:.2f}",
        "raw_auc_mean": np.mean(auc_folds),
        "raw_pr_auc_mean": np.mean(pr_auc_folds),
        "raw_f1_mean": np.mean(f1_folds),
    })

res_df = pd.DataFrame(results_summary)
print(res_df[["Model", "ROC-AUC", "PR-AUC", "Accuracy", "Precision", "Recall", "F1", "Brier Score", "Time (s)"]].to_string(index=False))

# ── 3. Chronological Out-of-Time (OOT) Evaluation ─────────────────────────────
print("\n" + "=" * 80)
print(" EXPERIMENT 2: CHRONOLOGICAL OUT-OF-TIME (OOT) GENERALIZATION AUDIT")
print(" Train: 2025-06-01 to 2025-11-01 (historical past)")
print(" Test:  2026-01-01 to 2026-03-01 (future operational period)")
print("=" * 80)

oot_train_mask = df['as_of_date'] <= '2025-11-01'
oot_test_mask  = df['as_of_date'] >= '2026-01-01'

X_oot_tr, y_oot_tr = X[oot_train_mask], y[oot_train_mask]
X_oot_te, y_oot_te = X[oot_test_mask], y[oot_test_mask]

print(f"OOT Train set: {len(X_oot_tr):,} rows, churn rate: {y_oot_tr.mean()*100:.2f}%")
print(f"OOT Test set:  {len(X_oot_te):,} rows, churn rate: {y_oot_te.mean()*100:.2f}%")

oot_results = []
for name in [
    "1. Logistic Regression (balanced)",
    "3. Random Forest (balanced, depth=6)",
    "5. Baseline XGBoost (depth=4, weight=2.26)",
    "6. Tuned XGBoost Cand-B (depth=3, weight=1.8)",
    "8. Calibrated XGBoost (Sigmoid)"
]:
    clf = models[name]
    pipe = Pipeline([("prep", get_preprocessor()), ("clf", clf)])
    pipe.fit(X_oot_tr, y_oot_tr)
    
    te_proba = pipe.predict_proba(X_oot_te)[:, 1]
    te_pred  = (te_proba >= 0.50).astype(int)
    
    auc = roc_auc_score(y_oot_te, te_proba)
    pr_auc = average_precision_score(y_oot_te, te_proba)
    acc = accuracy_score(y_oot_te, te_pred)
    prec = precision_score(y_oot_te, te_pred)
    rec = recall_score(y_oot_te, te_pred)
    f1 = f1_score(y_oot_te, te_pred)
    brier = brier_score_loss(y_oot_te, te_proba)
    cm = confusion_matrix(y_oot_te, te_pred)
    
    oot_results.append({
        "Model": name,
        "OOT ROC-AUC": round(auc, 4),
        "OOT PR-AUC": round(pr_auc, 4),
        "OOT Accuracy": f"{acc*100:.2f}%",
        "OOT Precision": f"{prec*100:.2f}%",
        "OOT Recall": f"{rec*100:.2f}%",
        "OOT F1": round(f1, 4),
        "OOT Brier": round(brier, 4),
        "Confusion (TN,FP,FN,TP)": f"({cm[0,0]},{cm[0,1]},{cm[1,0]},{cm[1,1]})"
    })

oot_df = pd.DataFrame(oot_results)
print(oot_df.to_string(index=False))

# ── 4. Decision Threshold & Retention Cost Sensitivity Curve ──────────────────
print("\n" + "=" * 80)
print(" EXPERIMENT 3: DECISION THRESHOLD & RETENTION COST ANALYSIS (CANDIDATE B)")
print(" Assumptions: Marketing retention outreach cost = $10/contact, Value of saved customer = $100")
print(" Expected Net Profit = (Saved Churners * $100) - (All Contacted Users * $10)")
print("=" * 80)

cand_b_oof = oof_dict["6. Tuned XGBoost Cand-B (depth=3, weight=1.8)"]["probas"]
cost_per_contact = 10.0
value_per_saved = 100.0
success_rate = 0.30  # Assume retention campaign re-engages 30% of contacted true churners

thresh_analysis = []
for th in np.arange(0.30, 0.72, 0.05):
    th = round(float(th), 2)
    preds = (cand_b_oof >= th).astype(int)
    cm = confusion_matrix(y_dev, preds)
    tn, fp, fn, tp = cm.ravel()
    
    n_contacted = int(tp + fp)
    n_saved = tp * success_rate
    campaign_cost = n_contacted * cost_per_contact
    gross_revenue = n_saved * value_per_saved
    net_profit = gross_revenue - campaign_cost
    roi_pct = (net_profit / campaign_cost * 100) if campaign_cost > 0 else 0
    
    thresh_analysis.append({
        "Threshold": th,
        "Accuracy": f"{accuracy_score(y_dev, preds)*100:.2f}%",
        "Precision": f"{precision_score(y_dev, preds)*100:.2f}%",
        "Recall": f"{recall_score(y_dev, preds)*100:.2f}%",
        "F1": round(f1_score(y_dev, preds), 4),
        "Contacted": n_contacted,
        "False Alarms (FP)": fp,
        "True Churners (TP)": tp,
        "Campaign Cost ($)": f"${campaign_cost:,.0f}",
        "Net Profit ($)": f"${net_profit:,.0f}",
        "ROI (%)": f"{roi_pct:.1f}%"
    })

th_df = pd.DataFrame(thresh_analysis)
print(th_df.to_string(index=False))
