import sys
sys.path.insert(0, ".")

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder, FunctionTransformer
from sklearn.impute import SimpleImputer
from xgboost import XGBClassifier
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score, accuracy_score, precision_score, recall_score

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

sgkf_outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
dev_idx, test_idx = next(sgkf_outer.split(X, y, groups))
X_dev, y_dev, groups_dev = X.iloc[dev_idx].copy(), y.iloc[dev_idx].copy(), groups.iloc[dev_idx].copy()

def engineer_features(df_in):
    d = df_in.copy()
    d['recency_spread'] = d['days_since_last_order'] - d['days_since_last_login']
    d['order_inactivity_ratio'] = d['days_since_last_order'] / (d['tenure_days'] + 1.0)
    d['recent_spend_share'] = d['spend_30d'] / (d['total_spend'] + 1.0)
    d['recent_order_share'] = d['orders_30d'] / (d['order_count'] + 1.0)
    d['activity_density'] = d['activity_event_count_30d'] / (d['active_days_30d'] + 1.0)
    d['cart_conversion_rate'] = d['orders_30d'] / (d['cart_actions_30d'] + 1.0)
    d['browse_breadth_rate'] = d['distinct_products_viewed_30d'] / (d['product_views_30d'] + 1.0)
    d['is_dormant_30d'] = ((d['activity_event_count_30d'] == 0) & (d['orders_30d'] == 0)).astype(float)
    return d

fe_func = FunctionTransformer(engineer_features)
X_dev_fe = engineer_features(X_dev)
fe_num_cols = [c for c in X_dev_fe.select_dtypes(include=[np.number]).columns]

prep_raw = ColumnTransformer([
    ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), num_cols),
    ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat_cols),
])

prep_fe = ColumnTransformer([
    ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), fe_num_cols),
    ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat_cols),
])

cand_b_params = {
    "n_estimators": 220, "max_depth": 3, "learning_rate": 0.04,
    "subsample": 0.85, "colsample_bytree": 0.75, "scale_pos_weight": 1.8,
    "reg_alpha": 1.5, "reg_lambda": 5.0, "min_child_weight": 6,
    "random_state": 42, "n_jobs": -1, "eval_metric": "logloss"
}

cv_inner = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)

print("=== COMPARING RAW 21-FEATURE PIPELINE VS ENGINEERED 29-FEATURE PIPELINE ON DEV GROUP-CV ===")

auc_raw, pr_raw, f1_raw = [], [], []
auc_fe, pr_fe, f1_fe = [], [], []

for fold, (tr_i, val_i) in enumerate(cv_inner.split(X_dev, y_dev, groups_dev)):
    # Raw Pipeline
    pipe_raw = Pipeline([("prep", prep_raw), ("clf", XGBClassifier(**cand_b_params))])
    pipe_raw.fit(X_dev.iloc[tr_i], y_dev.iloc[tr_i])
    p_raw = pipe_raw.predict_proba(X_dev.iloc[val_i])[:, 1]
    auc_raw.append(roc_auc_score(y_dev.iloc[val_i], p_raw))
    pr_raw.append(average_precision_score(y_dev.iloc[val_i], p_raw))
    f1_raw.append(f1_score(y_dev.iloc[val_i], (p_raw >= 0.5).astype(int)))
    
    # Feature-Engineered Pipeline
    pipe_fe = Pipeline([("fe", fe_func), ("prep", prep_fe), ("clf", XGBClassifier(**cand_b_params))])
    pipe_fe.fit(X_dev.iloc[tr_i], y_dev.iloc[tr_i])
    p_fe = pipe_fe.predict_proba(X_dev.iloc[val_i])[:, 1]
    auc_fe.append(roc_auc_score(y_dev.iloc[val_i], p_fe))
    pr_fe.append(average_precision_score(y_dev.iloc[val_i], p_fe))
    f1_fe.append(f1_score(y_dev.iloc[val_i], (p_fe >= 0.5).astype(int)))

print(f"Raw 21-Feature Pipeline (29 post-OHE):")
print(f"  ROC-AUC: {np.mean(auc_raw):.4f} +/- {np.std(auc_raw):.4f}")
print(f"  PR-AUC:  {np.mean(pr_raw):.4f} +/- {np.std(pr_raw):.4f}")
print(f"  F1:      {np.mean(f1_raw):.4f} +/- {np.std(f1_raw):.4f}")

print(f"\nEngineered 29-Feature Pipeline (37 post-OHE):")
print(f"  ROC-AUC: {np.mean(auc_fe):.4f} +/- {np.std(auc_fe):.4f}")
print(f"  PR-AUC:  {np.mean(pr_fe):.4f} +/- {np.std(pr_fe):.4f}")
print(f"  F1:      {np.mean(f1_fe):.4f} +/- {np.std(f1_fe):.4f}")

delta_auc = np.mean(auc_fe) - np.mean(auc_raw)
print(f"\nEmpirical Delta from Feature Engineering: {delta_auc:+.4f} ROC-AUC")
