import sys
import time
import os
import json
import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder, FunctionTransformer
from sklearn.impute import SimpleImputer
from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier
from sklearn.calibration import CalibratedClassifierCV
from xgboost import XGBClassifier
from sklearn.metrics import (
    roc_auc_score, average_precision_score, accuracy_score,
    precision_score, recall_score, f1_score, confusion_matrix,
    brier_score_loss
)
import shap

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

df_fe = engineer_features(df)
fe_num_cols = [c for c in df_fe.select_dtypes(include=[np.number]).columns if c not in ["churn"]]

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

def get_candidate_models():
    return {
        "Random Forest (balanced, d=6)": RandomForestClassifier(
            n_estimators=200, max_depth=6, min_samples_split=8, min_samples_leaf=4,
            class_weight="balanced", random_state=42, n_jobs=-1
        ),
        "Extra Trees (balanced, d=6)": ExtraTreesClassifier(
            n_estimators=200, max_depth=6, min_samples_split=8, min_samples_leaf=4,
            class_weight="balanced", random_state=42, n_jobs=-1
        ),
        "Tuned XGBoost Cand-B": XGBClassifier(
            n_estimators=220, max_depth=3, learning_rate=0.04,
            subsample=0.85, colsample_bytree=0.75, scale_pos_weight=1.8,
            reg_alpha=1.5, reg_lambda=5.0, min_child_weight=6,
            random_state=42, n_jobs=-1, eval_metric="logloss"
        ),
        "Calibrated XGBoost (Sigmoid)": CalibratedClassifierCV(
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

# Split Dev Set (Outer StratifiedGroupKFold holdout: 870 dev customers, 6,264 rows)
sgkf_outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
X_raw = df[raw_num_cols + cat_cols]
y = df["churn"]
groups = df["user_id"]
dev_idx, test_idx = next(sgkf_outer.split(X_raw, y, groups))

X_dev_raw = X_raw.iloc[dev_idx].copy()
X_dev_fe = df_fe[fe_num_cols + cat_cols].iloc[dev_idx].copy()
y_dev = y.iloc[dev_idx].copy()
groups_dev = groups.iloc[dev_idx].copy()

cv_inner = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)

print("=" * 90)
print("PART 1: 5-FOLD CUSTOMER-GROUPED CROSS-VALIDATION (UNSEEN CUSTOMERS GENERALIZATION)")
print(f"Dev Cohort: {len(X_dev_raw)} rows, {groups_dev.nunique()} unique customers, churn={y_dev.mean()*100:.2f}%")
print("=" * 90)

def run_group_cv(models_dict, X_data, preprocessor_fn):
    results = {}
    oof_probas = {}
    for name, clf in models_dict.items():
        auc_l, pr_l, acc_l, prec_l, rec_l, f1_l, brier_l = [], [], [], [], [], [], []
        oof_p = np.zeros(len(y_dev))
        t0 = time.time()
        for tr_i, val_i in cv_inner.split(X_data, y_dev, groups_dev):
            pipe = Pipeline([("prep", preprocessor_fn()), ("clf", clf)])
            pipe.fit(X_data.iloc[tr_i], y_dev.iloc[tr_i])
            proba = pipe.predict_proba(X_data.iloc[val_i])[:, 1]
            pred = (proba >= 0.5).astype(int)
            auc_l.append(roc_auc_score(y_dev.iloc[val_i], proba))
            pr_l.append(average_precision_score(y_dev.iloc[val_i], proba))
            acc_l.append(accuracy_score(y_dev.iloc[val_i], pred))
            prec_l.append(precision_score(y_dev.iloc[val_i], pred))
            rec_l.append(recall_score(y_dev.iloc[val_i], pred))
            f1_l.append(f1_score(y_dev.iloc[val_i], pred))
            brier_l.append(brier_score_loss(y_dev.iloc[val_i], proba))
            oof_p[val_i] = proba
        dur = time.time() - t0
        k = len(auc_l)
        ci_auc = 1.96 * (np.std(auc_l, ddof=1) / np.sqrt(k))
        results[name] = {
            "roc_auc_mean": np.mean(auc_l),
            "roc_auc_std": np.std(auc_l),
            "roc_auc_ci": (np.mean(auc_l) - ci_auc, np.mean(auc_l) + ci_auc),
            "pr_auc_mean": np.mean(pr_l),
            "pr_auc_std": np.std(pr_l),
            "accuracy": np.mean(acc_l),
            "precision": np.mean(prec_l),
            "recall": np.mean(rec_l),
            "f1_mean": np.mean(f1_l),
            "f1_std": np.std(f1_l),
            "brier": np.mean(brier_l),
            "duration": dur,
            "cm": confusion_matrix(y_dev, (oof_p >= 0.5).astype(int)).tolist()
        }
        oof_probas[name] = oof_p
    return results, oof_probas

print("\n--- A. Raw 21-Feature Pipeline (29 Post-OHE) ---")
res_raw_cv, oof_raw_cv = run_group_cv(get_candidate_models(), X_dev_raw, get_raw_preprocessor)
for name, m in res_raw_cv.items():
    print(f"{name:32s} | AUC: {m['roc_auc_mean']:.4f} +/- {m['roc_auc_std']:.4f} [95% CI: {m['roc_auc_ci'][0]:.4f}, {m['roc_auc_ci'][1]:.4f}] | PR-AUC: {m['pr_auc_mean']:.4f} | Acc: {m['accuracy']*100:.2f}% | Prec: {m['precision']*100:.2f}% | Rec: {m['recall']*100:.2f}% | F1: {m['f1_mean']:.4f} | Brier: {m['brier']:.4f}")

print("\n--- B. Experimental 29-Feature Pipeline (37 Post-OHE with 8 Engineered Ratios) ---")
res_fe_cv, oof_fe_cv = run_group_cv(get_candidate_models(), X_dev_fe, get_fe_preprocessor)
for name, m in res_fe_cv.items():
    delta = m['roc_auc_mean'] - res_raw_cv[name]['roc_auc_mean']
    print(f"{name:32s} | AUC: {m['roc_auc_mean']:.4f} +/- {m['roc_auc_std']:.4f} (Delta: {delta:+.4f}) | PR-AUC: {m['pr_auc_mean']:.4f} | Acc: {m['accuracy']*100:.2f}% | Prec: {m['precision']*100:.2f}% | Rec: {m['recall']*100:.2f}% | F1: {m['f1_mean']:.4f} | Brier: {m['brier']:.4f}")

print("\n" + "=" * 90)
print("PART 2: CHRONOLOGICAL OUT-OF-TIME (OOT) BENCHMARK WITH DISAGGREGATED ANALYSIS")
print("=" * 90)

# Chronological split
df_oot_train = df[df["as_of_date"] <= "2025-11-01"].copy()
df_oot_test = df[df["as_of_date"] >= "2026-01-01"].copy()

train_users = set(df_oot_train["user_id"].unique())
test_users = set(df_oot_test["user_id"].unique())
existing_users = test_users.intersection(train_users)
new_users = test_users - train_users

print(f"OOT Train Set: {len(df_oot_train)} rows, {len(train_users)} customers (as_of <= 2025-11-01), Churn: {df_oot_train['churn'].mean()*100:.2f}%")
print(f"OOT Test Set Total: {len(df_oot_test)} rows, {len(test_users)} customers (as_of >= 2026-01-01), Churn: {df_oot_test['churn'].mean()*100:.2f}%")
print(f"  - Subgroup 1 (Existing Customers / Future Snapshots): {len(df_oot_test[df_oot_test['user_id'].isin(existing_users)])} rows, {len(existing_users)} customers, Churn: {df_oot_test[df_oot_test['user_id'].isin(existing_users)]['churn'].mean()*100:.2f}%")
print(f"  - Subgroup 2 (New Customers / Entirely Unseen):      {len(df_oot_test[df_oot_test['user_id'].isin(new_users)])} rows, {len(new_users)} customers, Churn: {df_oot_test[df_oot_test['user_id'].isin(new_users)]['churn'].mean()*100:.2f}%")

def eval_oot(models_dict, df_tr, df_te, num_features, preproc_fn, label_prefix="Raw"):
    X_tr = df_tr[num_features + cat_cols]
    y_tr = df_tr["churn"]
    X_te = df_te[num_features + cat_cols]
    y_te = df_te["churn"]
    
    is_existing = df_te["user_id"].isin(existing_users).values
    is_new = df_te["user_id"].isin(new_users).values
    
    results = {}
    for name, clf in models_dict.items():
        pipe = Pipeline([("prep", preproc_fn()), ("clf", clf)])
        pipe.fit(X_tr, y_tr)
        proba_all = pipe.predict_proba(X_te)[:, 1]
        pred_all = (proba_all >= 0.5).astype(int)
        
        # All
        auc_all = roc_auc_score(y_te, proba_all)
        pr_all = average_precision_score(y_te, proba_all)
        acc_all = accuracy_score(y_te, pred_all)
        prec_all = precision_score(y_te, pred_all)
        rec_all = recall_score(y_te, pred_all)
        f1_all = f1_score(y_te, pred_all)
        brier_all = brier_score_loss(y_te, proba_all)
        cm_all = confusion_matrix(y_te, pred_all).tolist()
        
        # Existing customers future snapshots
        y_exist = y_te[is_existing]
        proba_exist = proba_all[is_existing]
        pred_exist = pred_all[is_existing]
        auc_exist = roc_auc_score(y_exist, proba_exist)
        pr_exist = average_precision_score(y_exist, proba_exist)
        acc_exist = accuracy_score(y_exist, pred_exist)
        prec_exist = precision_score(y_exist, pred_exist)
        rec_exist = recall_score(y_exist, pred_exist)
        f1_exist = f1_score(y_exist, pred_exist)
        brier_exist = brier_score_loss(y_exist, proba_exist)
        cm_exist = confusion_matrix(y_exist, pred_exist).tolist()
        
        # New customers future snapshots
        y_new = y_te[is_new]
        proba_new = proba_all[is_new]
        pred_new = pred_all[is_new]
        auc_new = roc_auc_score(y_new, proba_new)
        pr_new = average_precision_score(y_new, proba_new)
        acc_new = accuracy_score(y_new, pred_new)
        prec_new = precision_score(y_new, pred_new)
        rec_new = recall_score(y_new, pred_new)
        f1_new = f1_score(y_new, pred_new)
        brier_new = brier_score_loss(y_new, proba_new)
        cm_new = confusion_matrix(y_new, pred_new).tolist()
        
        results[name] = {
            "all": {"auc": auc_all, "pr_auc": pr_all, "acc": acc_all, "prec": prec_all, "rec": rec_all, "f1": f1_all, "brier": brier_all, "cm": cm_all, "proba": proba_all},
            "existing": {"auc": auc_exist, "pr_auc": pr_exist, "acc": acc_exist, "prec": prec_exist, "rec": rec_exist, "f1": f1_exist, "brier": brier_exist, "cm": cm_exist},
            "new": {"auc": auc_new, "pr_auc": pr_new, "acc": acc_new, "prec": prec_new, "rec": rec_new, "f1": f1_new, "brier": brier_new, "cm": cm_new}
        }
    return results

print("\n--- OOT Performance (Raw 21 Features) ---")
res_oot_raw = eval_oot(get_candidate_models(), df_oot_train, df_oot_test, raw_num_cols, get_raw_preprocessor, "Raw")
for name, m in res_oot_raw.items():
    print(f"\nModel: {name}")
    print(f"  TOTAL OOT TEST (3,220 rows)   | AUC: {m['all']['auc']:.4f} | PR-AUC: {m['all']['pr_auc']:.4f} | Acc: {m['all']['acc']*100:.2f}% | Prec: {m['all']['prec']*100:.2f}% | Rec: {m['all']['rec']*100:.2f}% | F1: {m['all']['f1']:.4f} | Brier: {m['all']['brier']:.4f} | CM: {m['all']['cm']}")
    print(f"  EXISTING USERS (2,565 rows)   | AUC: {m['existing']['auc']:.4f} | PR-AUC: {m['existing']['pr_auc']:.4f} | Acc: {m['existing']['acc']*100:.2f}% | Prec: {m['existing']['prec']*100:.2f}% | Rec: {m['existing']['rec']*100:.2f}% | F1: {m['existing']['f1']:.4f} | Brier: {m['existing']['brier']:.4f} | CM: {m['existing']['cm']}")
    print(f"  NEW/UNSEEN USERS (655 rows)   | AUC: {m['new']['auc']:.4f} | PR-AUC: {m['new']['pr_auc']:.4f} | Acc: {m['new']['acc']*100:.2f}% | Prec: {m['new']['prec']*100:.2f}% | Rec: {m['new']['rec']*100:.2f}% | F1: {m['new']['f1']:.4f} | Brier: {m['new']['brier']:.4f} | CM: {m['new']['cm']}")

df_fe_tr = engineer_features(df_oot_train)
df_fe_te = engineer_features(df_oot_test)
print("\n--- OOT Performance (Experimental 29 Features with 8 Engineered Ratios) ---")
res_oot_fe = eval_oot(get_candidate_models(), df_fe_tr, df_fe_te, fe_num_cols, get_fe_preprocessor, "FE")
for name, m in res_oot_fe.items():
    print(f"\nModel: {name} (FE)")
    delta_all = m['all']['auc'] - res_oot_raw[name]['all']['auc']
    delta_exist = m['existing']['auc'] - res_oot_raw[name]['existing']['auc']
    delta_new = m['new']['auc'] - res_oot_raw[name]['new']['auc']
    print(f"  TOTAL OOT TEST (3,220 rows)   | AUC: {m['all']['auc']:.4f} (Delta: {delta_all:+.4f}) | PR-AUC: {m['all']['pr_auc']:.4f} | F1: {m['all']['f1']:.4f} | Brier: {m['all']['brier']:.4f}")
    print(f"  EXISTING USERS (2,565 rows)   | AUC: {m['existing']['auc']:.4f} (Delta: {delta_exist:+.4f}) | PR-AUC: {m['existing']['pr_auc']:.4f} | F1: {m['existing']['f1']:.4f} | Brier: {m['existing']['brier']:.4f}")
    print(f"  NEW/UNSEEN USERS (655 rows)   | AUC: {m['new']['auc']:.4f} (Delta: {delta_new:+.4f}) | PR-AUC: {m['new']['pr_auc']:.4f} | F1: {m['new']['f1']:.4f} | Brier: {m['new']['brier']:.4f}")

print("\n" + "=" * 90)
print("PART 3: THRESHOLD & ECONOMIC RETENTION CAMPAIGN COST ANALYSIS")
print("Outreach Cost = $10/contact, CLV = $100, Retention Success Rate = 30%")
print("Net Profit = (TP * 0.3 * $100) - ((TP + FP) * $10) = 20*TP - 10*FP")
print("=" * 90)

thresholds = [0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]

# Evaluate on Tuned XGBoost Cand-B and Extra Trees
for model_key in ["Tuned XGBoost Cand-B", "Extra Trees (balanced, d=6)"]:
    print(f"\n--- Threshold Cost/ROI Analysis for {model_key} (OOT Total Test: 3,220 Rows) ---")
    proba = res_oot_raw[model_key]["all"]["proba"]
    y_true = df_oot_test["churn"].values
    
    print(f"{'Thresh':6s} | {'Acc':6s} | {'Prec':6s} | {'Rec':6s} | {'F1':6s} | {'Contacted':9s} | {'FP':5s} | {'TP':5s} | {'Cost':9s} | {'Net Profit':10s} | {'ROI':6s}")
    for t in thresholds:
        p_bin = (proba >= t).astype(int)
        tn, fp, fn, tp = confusion_matrix(y_true, p_bin).ravel()
        acc = accuracy_score(y_true, p_bin)
        prec = precision_score(y_true, p_bin) if (tp+fp) > 0 else 0
        rec = recall_score(y_true, p_bin)
        f1 = f1_score(y_true, p_bin)
        contacted = tp + fp
        cost = contacted * 10
        net_profit = (tp * 20) - (fp * 10)
        roi = (net_profit / cost * 100) if cost > 0 else 0
        print(f"{t:6.2f} | {acc*100:5.2f}% | {prec*100:5.2f}% | {rec*100:5.2f}% | {f1:6.4f} | {contacted:9d} | {fp:5d} | {tp:5d} | ${cost:7,d} | ${net_profit:8,d} | {roi:5.1f}%")

print("\n" + "=" * 90)
print("PART 4: SHAP EXPLANATIONS, INFERENCE LATENCY & ARTIFACT COMPATIBILITY AUDIT")
print("=" * 90)

prep_fit = get_raw_preprocessor().fit(X_dev_raw)
X_trans_1 = prep_fit.transform(X_dev_raw.iloc[:1])
X_trans_100 = prep_fit.transform(X_dev_raw.iloc[:100])

for name, clf in get_candidate_models().items():
    pipe = Pipeline([("prep", get_raw_preprocessor()), ("clf", clf)])
    pipe.fit(X_dev_raw, y_dev)
    fitted_clf = pipe.named_steps["clf"]
    
    print(f"\nModel: {name}")
    # Single prediction latency
    t0 = time.time()
    for _ in range(50):
        pipe.predict_proba(X_dev_raw.iloc[:1])
    lat_single = (time.time() - t0) / 50 * 1000
    
    # Batch 100 latency
    t0 = time.time()
    for _ in range(10):
        pipe.predict_proba(X_dev_raw.iloc[:100])
    lat_batch = (time.time() - t0) / 10 * 1000
    print(f"  Predict Latency: Single={lat_single:.2f} ms | Batch(100)={lat_batch:.2f} ms")
    
    # SHAP compatibility
    try:
        exp = shap.TreeExplainer(fitted_clf)
        vals_1 = exp.shap_values(X_trans_1)
        shape_1 = getattr(vals_1, "shape", None)
        print(f"  TreeSHAP Compatibility: SUCCESS | Raw output shape: {shape_1}")
        
        # Test batch TreeSHAP latency
        t0 = time.time()
        vals_100 = exp.shap_values(X_trans_100)
        shap_lat_100 = (time.time() - t0) * 1000
        print(f"  TreeSHAP Latency (100 rows): {shap_lat_100:.2f} ms")
        
        # Check compatibility with predictor.py
        # predictor.py does: shap_vals = explainer.shap_values(X_transformed)[0]; float(shap_vals[idx])
        try:
            val_0 = float(vals_1[0][0])
            print(f"  predictor.py 1D Vector Compatibility: PASSED (scalar float conversion succeeded: {val_0:.4f})")
        except Exception as ex:
            print(f"  predictor.py 1D Vector Compatibility: FAILED ({type(ex).__name__}: {ex})")
            
    except Exception as e:
        print(f"  TreeSHAP Compatibility: FAILED ({type(e).__name__}: {e})")

print("\n" + "=" * 90)
print("RESEARCH EVALUATION COMPLETE")
print("=" * 90)
