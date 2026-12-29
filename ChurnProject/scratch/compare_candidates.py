import json
import time
import numpy as np
import pandas as pd
from pathlib import Path
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.ensemble import RandomForestClassifier
from xgboost import XGBClassifier
from sklearn.metrics import (
    roc_auc_score, average_precision_score, accuracy_score,
    precision_score, recall_score, f1_score, confusion_matrix
)
import shap

df = pd.read_csv("c:/Users/vinus/OneDrive/Desktop/Majorproject/ChurnProject/data/lumawear_churn_dataset.csv")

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

# Frozen Outer Customer Holdout (80% dev, 20% test)
sgkf_outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
dev_idx, test_idx = next(sgkf_outer.split(X, y, groups))

X_dev, y_dev, groups_dev = X.iloc[dev_idx], y.iloc[dev_idx], groups.iloc[dev_idx]
X_test, y_test, groups_test = X.iloc[test_idx], y.iloc[test_idx], groups.iloc[test_idx]

print(f"Dev cohort: {len(X_dev)} rows ({groups_dev.nunique()} customers, churn: {y_dev.mean()*100:.2f}%)")
print(f"Test cohort: {len(X_test)} rows ({groups_test.nunique()} customers, churn: {y_test.mean()*100:.2f}%)")

def build_preprocessor():
    return ColumnTransformer(
        transformers=[
            ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), num_cols),
            ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat_cols),
        ],
        remainder="drop"
    )

cv_inner = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)

# Models to compare
models = {
    "Baseline XGBoost": XGBClassifier(
        n_estimators=180, max_depth=4, learning_rate=0.05,
        subsample=0.8, colsample_bytree=0.8, scale_pos_weight=2.2654,
        reg_alpha=1.0, reg_lambda=3.0, min_child_weight=5,
        random_state=42, n_jobs=-1, eval_metric="logloss"
    ),
    "Tuned XGBoost (Candidate B)": XGBClassifier(
        n_estimators=220, max_depth=3, learning_rate=0.04,
        subsample=0.85, colsample_bytree=0.75, scale_pos_weight=1.8,
        reg_alpha=1.5, reg_lambda=5.0, min_child_weight=6,
        random_state=42, n_jobs=-1, eval_metric="logloss"
    ),
    "Random Forest (Candidate RF)": RandomForestClassifier(
        n_estimators=200, max_depth=6, min_samples_split=8,
        min_samples_leaf=4, class_weight="balanced",
        random_state=42, n_jobs=-1
    )
}

print("\n=== RUNNING 5-FOLD CUSTOMER-GROUPED CROSS-VALIDATION ON DEV SET ===")
cv_results = {}

for name, clf in models.items():
    auc_scores = []
    pr_auc_scores = []
    acc_scores = []
    prec_scores = []
    rec_scores = []
    f1_scores = []
    oof_probas = np.zeros(len(y_dev))
    oof_preds = np.zeros(len(y_dev))
    
    t0 = time.time()
    for fold, (train_i, val_i) in enumerate(cv_inner.split(X_dev, y_dev, groups_dev)):
        pipe = Pipeline([("prep", build_preprocessor()), ("clf", clf)])
        pipe.fit(X_dev.iloc[train_i], y_dev.iloc[train_i])
        
        proba = pipe.predict_proba(X_dev.iloc[val_i])[:, 1]
        pred = (proba >= 0.5).astype(int)
        
        auc_scores.append(roc_auc_score(y_dev.iloc[val_i], proba))
        pr_auc_scores.append(average_precision_score(y_dev.iloc[val_i], proba))
        acc_scores.append(accuracy_score(y_dev.iloc[val_i], pred))
        prec_scores.append(precision_score(y_dev.iloc[val_i], pred))
        rec_scores.append(recall_score(y_dev.iloc[val_i], pred))
        f1_scores.append(f1_score(y_dev.iloc[val_i], pred))
        
        oof_probas[val_i] = proba
        oof_preds[val_i] = pred
        
    duration = time.time() - t0
    cv_results[name] = {
        "auc_mean": np.mean(auc_scores),
        "auc_std": np.std(auc_scores),
        "pr_auc_mean": np.mean(pr_auc_scores),
        "pr_auc_std": np.std(pr_auc_scores),
        "acc_mean": np.mean(acc_scores),
        "prec_mean": np.mean(prec_scores),
        "rec_mean": np.mean(rec_scores),
        "f1_mean": np.mean(f1_scores),
        "duration": duration,
        "oof_probas": oof_probas,
        "oof_preds": oof_preds
    }
    
    print(f"\n{name} (in {duration:.1f}s):")
    print(f"  Group CV ROC-AUC: {np.mean(auc_scores):.4f} +/- {np.mean(auc_scores):.4f}")
    print(f"  Group CV PR-AUC:  {np.mean(pr_auc_scores):.4f} +/- {np.std(pr_auc_scores):.4f}")
    print(f"  Accuracy (0.50):  {np.mean(acc_scores)*100:.2f}%")
    print(f"  Precision (0.50): {np.mean(prec_scores)*100:.2f}%")
    print(f"  Recall (0.50):    {np.mean(rec_scores)*100:.2f}%")
    print(f"  F1-Score (0.50):  {np.mean(f1_scores):.4f}")

# Threshold tuning on Dev out-of-fold validation
print("\n=== THRESHOLD TUNING ON DEV OOF PREDICTIONS ===")
for name in ["Tuned XGBoost (Candidate B)", "Random Forest (Candidate RF)"]:
    print(f"\n--- {name} Threshold Sweep ---")
    oof_p = cv_results[name]["oof_probas"]
    best_th = 0.50
    best_f1 = 0.0
    for th in np.arange(0.35, 0.65, 0.02):
        th = round(float(th), 2)
        preds = (oof_p >= th).astype(int)
        f = f1_score(y_dev, preds)
        p = precision_score(y_dev, preds)
        r = recall_score(y_dev, preds)
        a = accuracy_score(y_dev, preds)
        if f > best_f1:
            best_f1 = f
            best_th = th
        if th in [0.40, 0.44, 0.48, 0.50, 0.52, 0.56]:
            print(f"  Thresh {th:.2f} -> Acc: {a*100:.2f}%, Prec: {p*100:.2f}%, Rec: {r*100:.2f}%, F1: {f:.4f}")
    print(f"  -> Optimal Threshold for F1: {best_th:.2f} (Peak F1: {best_f1:.4f})")
