import pandas as pd
import numpy as np
import json
from pathlib import Path
from sklearn.model_selection import StratifiedGroupKFold, ParameterSampler
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.base import clone
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from xgboost import XGBClassifier
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score, precision_score, recall_score, accuracy_score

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

# Baseline current configuration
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
    "n_jobs": 2,
    "eval_metric": "logloss"
}

def evaluate_params(params):
    auc_list = []
    pr_auc_list = []
    oof_preds = np.zeros(len(y_dev))
    oof_probas = np.zeros(len(y_dev))
    
    for train_idx, val_idx in cv_inner.split(X_dev, y_dev, groups_dev):
        inner_splitter = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=42)
        fit_rel, stop_rel = next(inner_splitter.split(
            X_dev.iloc[train_idx],
            y_dev.iloc[train_idx],
            groups_dev.iloc[train_idx],
        ))
        fit_idx = train_idx[fit_rel]
        stop_idx = train_idx[stop_rel]

        early_preprocessor = clone(preprocessor)
        X_fit = early_preprocessor.fit_transform(X_dev.iloc[fit_idx])
        X_stop = early_preprocessor.transform(X_dev.iloc[stop_idx])
        early_params = params.copy()
        early_params["early_stopping_rounds"] = 30
        early_clf = XGBClassifier(**early_params)
        early_clf.fit(
            X_fit,
            y_dev.iloc[fit_idx],
            eval_set=[(X_stop, y_dev.iloc[stop_idx])],
            verbose=False,
        )
        best_n_estimators = int(getattr(early_clf, "best_iteration", params["n_estimators"] - 1)) + 1

        fold_preprocessor = clone(preprocessor)
        X_tr = fold_preprocessor.fit_transform(X_dev.iloc[train_idx])
        X_val = fold_preprocessor.transform(X_dev.iloc[val_idx])
        y_tr, y_val = y_dev.iloc[train_idx], y_dev.iloc[val_idx]
        
        refit_params = params.copy()
        refit_params["n_estimators"] = best_n_estimators
        clf = XGBClassifier(**refit_params)
        clf.fit(X_tr, y_tr)
        
        proba = clf.predict_proba(X_val)[:, 1]
        auc_list.append(roc_auc_score(y_val, proba))
        pr_auc_list.append(average_precision_score(y_val, proba))
        oof_probas[val_idx] = proba
        oof_preds[val_idx] = (proba >= 0.5).astype(int)
        
    return {
        "mean_auc": np.mean(auc_list),
        "std_auc": np.std(auc_list),
        "mean_pr_auc": np.mean(pr_auc_list),
        "f1": f1_score(y_dev, oof_preds),
        "precision": precision_score(y_dev, oof_preds),
        "recall": recall_score(y_dev, oof_preds),
        "accuracy": accuracy_score(y_dev, oof_preds),
        "oof_probas": oof_probas
    }

base_res = evaluate_params(curr_params)
print("=== Baseline Current Config ===")
print(f"Group CV ROC-AUC: {base_res['mean_auc']:.4f} +/- {base_res['std_auc']:.4f}")
print(f"Group CV PR-AUC:  {base_res['mean_pr_auc']:.4f}")
print(f"Group CV F1 (0.5):{base_res['f1']:.4f}")
print(f"Group CV Rec (0.5):{base_res['recall']:.4f}")
print(f"Group CV Prec (0.5):{base_res['precision']:.4f}")
print(f"Group CV Acc (0.5):{base_res['accuracy']:.4f}")

# Randomized search; each candidate is evaluated using nested customer-grouped
# folds, with preprocessing fitted independently inside each split.
search_space = {
    "max_depth": [2, 3, 4, 5],
    "learning_rate": [0.02, 0.04, 0.06, 0.08],
    "n_estimators": [120, 180, 220, 280, 350],
    "min_child_weight": [3, 5, 7, 9],
    "gamma": [0.0, 0.1, 0.25, 0.5],
    "subsample": [0.7, 0.8, 0.9, 1.0],
    "colsample_bytree": [0.6, 0.7, 0.8, 0.9],
    "reg_alpha": [0.0, 0.5, 1.0, 1.5, 2.0],
    "reg_lambda": [2.0, 3.0, 5.0, 8.0, 10.0],
    "scale_pos_weight": [1.0, 1.5, 1.8, 2.0, 2.2654],
}
candidates = list(ParameterSampler(search_space, n_iter=8, random_state=42))

print("\n=== Randomized Search Candidates ===")
results = []
for i, cand in enumerate(candidates):
    p = curr_params.copy()
    p.update(cand)
    res = evaluate_params(p)
    results.append((res['mean_auc'], res['mean_pr_auc'], res['f1'], cand, p, res))
    print(f"Cand {i:2d}: AUC={res['mean_auc']:.4f}+-{res['std_auc']:.4f} | PR-AUC={res['mean_pr_auc']:.4f} | F1={res['f1']:.4f} | Prec={res['precision']:.4f} | Rec={res['recall']:.4f} | Acc={res['accuracy']:.4f} | {cand}")

# Sort by mean_auc
results.sort(key=lambda x: (x[0], x[1]), reverse=True)
best_auc, best_pr_auc, best_f1, best_cand, best_full_p, best_res = results[0]
print(f"\nTop Candidate by Group CV ROC-AUC: {best_auc:.4f} (PR-AUC: {best_pr_auc:.4f}, F1: {best_f1:.4f})")
print(f"Params: {best_cand}")

output_dir = Path("artifacts/research_xgb_randomized_tuning")
output_dir.mkdir(parents=True, exist_ok=True)
summary = {
    "evaluation_design": "5-fold StratifiedGroupKFold on development customers; nested grouped early-stopping split; preprocessing fitted inside every training partition",
    "selection_metric": "ROC-AUC, with PR-AUC as tie-breaker",
    "test_cohort_used": False,
    "test_cohort_disclosure": "The historical holdout was not used by this search, but prior development reports have inspected it; it is not an untouched independent evaluation set.",
    "baseline": {
        key: float(base_res[key])
        for key in ("mean_auc", "std_auc", "mean_pr_auc", "f1", "precision", "recall", "accuracy")
    },
    "trials": [
        {
            "params": candidate,
            "mean_roc_auc": float(auc),
            "std_roc_auc": float(metrics["std_auc"]),
            "mean_pr_auc": float(pr_auc),
            "oof_f1_at_0_5": float(metrics["f1"]),
            "oof_precision_at_0_5": float(metrics["precision"]),
            "oof_recall_at_0_5": float(metrics["recall"]),
            "oof_accuracy_at_0_5": float(metrics["accuracy"]),
        }
        for auc, pr_auc, _, candidate, _, metrics in results
    ],
    "best_params": best_full_p,
    "best_group_cv_roc_auc": float(best_auc),
    "best_group_cv_pr_auc": float(best_pr_auc),
    "best_oof_f1_at_0_5": float(best_f1),
}
with open(output_dir / "randomized_search_results.json", "w") as f:
    json.dump(summary, f, indent=2)
print(f"Saved development-only search results to {output_dir / 'randomized_search_results.json'}")
