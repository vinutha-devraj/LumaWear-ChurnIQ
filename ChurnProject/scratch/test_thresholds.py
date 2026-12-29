import pandas as pd
import numpy as np
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from xgboost import XGBClassifier
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score, precision_score, recall_score, accuracy_score, confusion_matrix

df = pd.read_csv("c:/Users/vinus/OneDrive/Desktop/Majorproject/ChurnProject/data/lumawear_churn_dataset.csv")
num_cols = [c for c in df.select_dtypes(include=[np.number]).columns if c not in ["churn"]]
cat_cols = ["preferred_order_category"]

X = df[num_cols + cat_cols]
y = df["churn"]
groups = df["user_id"]

# Disjoint customer holdout (80% dev, 20% test)
sgkf_outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
dev_idx, test_idx = next(sgkf_outer.split(X, y, groups))

X_dev, y_dev, groups_dev = X.iloc[dev_idx], y.iloc[dev_idx], groups.iloc[dev_idx]

preprocessor = ColumnTransformer(
    transformers=[
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), num_cols),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat_cols),
    ]
)

cv_inner = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
X_dev_trans = preprocessor.fit_transform(X_dev)

curr_params = {
    "n_estimators": 180,
    "max_depth": 4,
    "learning_rate": 0.05,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "scale_pos_weight": 2.2654,
    "reg_alpha": 1.0,
    "reg_lambda": 3.0,
    "min_child_weight": 5,
    "random_state": 42,
    "n_jobs": -1,
    "eval_metric": "logloss"
}

cand12_params = curr_params.copy()
cand12_params.update({
    'max_depth': 3,
    'scale_pos_weight': 1.8,
    'reg_alpha': 1.5,
    'reg_lambda': 5.0,
    'min_child_weight': 6,
    'n_estimators': 220,
    'subsample': 0.85,
    'colsample_bytree': 0.75
})

def get_oof(params):
    oof_probas = np.zeros(len(y_dev))
    for train_idx, val_idx in cv_inner.split(X_dev_trans, y_dev, groups_dev):
        X_tr, y_tr = X_dev_trans[train_idx], y_dev.iloc[train_idx]
        X_val = X_dev_trans[val_idx]
        clf = XGBClassifier(**params)
        clf.fit(X_tr, y_tr)
        oof_probas[val_idx] = clf.predict_proba(X_val)[:, 1]
    return oof_probas

oof_base = get_oof(curr_params)
oof_cand12 = get_oof(cand12_params)

thresholds = [0.35, 0.40, 0.45, 0.48, 0.50, 0.52, 0.55, 0.60]

print("=== Threshold Search on Candidate 12 (Tuned XGBoost) Out-Of-Fold Validation ===")
print(f"{'Thresh':<8} {'Accuracy':<10} {'Precision':<10} {'Recall':<10} {'F1':<10} {'Confusion (TN, FP, FN, TP)':<28}")
for th in thresholds:
    preds = (oof_cand12 >= th).astype(int)
    acc = accuracy_score(y_dev, preds)
    prec = precision_score(y_dev, preds)
    rec = recall_score(y_dev, preds)
    f1 = f1_score(y_dev, preds)
    cm = confusion_matrix(y_dev, preds).ravel()
    print(f"{th:<8.2f} {acc:<10.4f} {prec:<10.4f} {rec:<10.4f} {f1:<10.4f} {str(tuple(cm)):<28}")

print("\n=== Threshold Search on Current Baseline Out-Of-Fold Validation ===")
print(f"{'Thresh':<8} {'Accuracy':<10} {'Precision':<10} {'Recall':<10} {'F1':<10} {'Confusion (TN, FP, FN, TP)':<28}")
for th in thresholds:
    preds = (oof_base >= th).astype(int)
    acc = accuracy_score(y_dev, preds)
    prec = precision_score(y_dev, preds)
    rec = recall_score(y_dev, preds)
    f1 = f1_score(y_dev, preds)
    cm = confusion_matrix(y_dev, preds).ravel()
    print(f"{th:<8.2f} {acc:<10.4f} {prec:<10.4f} {rec:<10.4f} {f1:<10.4f} {str(tuple(cm)):<28}")
