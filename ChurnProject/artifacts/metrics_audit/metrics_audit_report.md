# LumaWear-ChurnIQ — Forensic Model Evaluation Metrics Audit Report

**Date:** 2026-10-15  
**Auditor:** Senior Backend & MLOps Security Engineer / Forensic ML Specialist  
**System:** LumaWear-ChurnIQ Customer Churn Prediction Engine  
**Dataset:** `ChurnProject/data/lumawear_churn_dataset.csv` (7,912 records, 1,096 unique customers)  
**Active Production Artifact Marker:** `ChurnProject/artifacts/active_model.txt` (`2b2147fd4057`)  
**Deliverable Path:** `ChurnProject/artifacts/metrics_audit/metrics_audit_report.md`  

---

## 1. Executive Summary & Audit Verdict

A rigorous, read-only forensic audit was conducted on all customer churn prediction evaluation metrics displayed across the LumaWear-ChurnIQ admin dashboard, Express backend, FastAPI inference service, and project documentation. 

### Key Findings at a Glance:
1. **The Four Metrics Demystified:**
   - **`0.8370 ± 0.0108` (~0.83):** The historical 5-fold cross-validation score of an unregularized, overfitted baseline model (`max_depth: 6`, 300 trees, in-sample training ROC-AUC `0.9736`) evaluated with standard row-level `StratifiedKFold` across all 7,912 rows.
   - **`0.8254 ± 0.0046`:** The row-level 5-fold cross-validation score of the regularized model (`max_depth: 4`, 180 trees, $\alpha=1.0, \lambda=3.0$, in-sample training ROC-AUC `0.8986`) on the development split (6,264 rows). Over 99.4% of validation customers leaked into the training folds.
   - **`0.7992 ± 0.0204`:** The true customer-disjoint 5-fold cross-validation score of the regularized model on the development split using `StratifiedGroupKFold(groups=user_id)`. Zero customer leakage between folds.
   - **`0.7955`:** The held-out test ROC-AUC evaluated on 1,648 rows from 226 completely disjoint customers using an intermediate development pipeline (`dev_pipeline`).
2. **Artifact Disconnect (Critical Audit Finding):**
   - The metrics recorded in `artifacts/2b2147fd4057/model_metadata.json` and rendered on the dashboard (`testRocAuc: 0.7955`, `cvGroupRocAuc: 0.7992`, `cvRocAuc: 0.8254`) correspond to an **intermediate development model** fitted strictly on `X_dev` (6,264 rows).
   - However, the serialized binary file currently deployed as `artifacts/2b2147fd4057/churn_pipeline.joblib` was retrained in Step 7 of `backend/trainer.py` on **100% of the dataset (7,912 rows)**, which included the 1,648 held-out test rows and all 226 test customers.
   - When evaluated directly on those 1,648 test rows, the deployed `churn_pipeline.joblib` achieves an inflated ROC-AUC of **`0.8772`**, proving the serialized production model has seen and memorized the supposed "held-out" test cohort.
3. **Safety & Invariance:**
   - No code or artifacts were modified.
   - `active_model.txt` remains strictly `2b2147fd4057`.
   - No models were retrained, no MongoDB collections were altered, and no Git commits or pushes were made.

---

## 2. Summary Comparison of Metrics

| Metric Label | Value | Evaluation Method | Cohort / Split | Customer Leakage | Artifact Evaluated | Source Location |
|---|---|---|---|---|---|---|
| **Historical Baseline CV** | `0.8370 ± 0.0108` | 5-Fold `StratifiedKFold` (Row-level) | Full dataset (7,912 rows, 1,096 customers) | **99.5% user overlap** across folds | Initial unregularized XGBoost (`depth=6`, $N=300$) | Git commit `ebaf573a` / Documentation |
| **Dashboard Row CV** | `0.8254 ± 0.0046` | 5-Fold `StratifiedKFold` (Row-level) | Dev split (6,264 rows, 870 customers) | **99.4% user overlap** across folds | Intermediate regularized XGBoost (`depth=4`, $N=180$) | `2b2147fd4057/model_metadata.json` (`auc_cv`) |
| **Dashboard Group CV** | `0.7992 ± 0.0204` | 5-Fold `StratifiedGroupKFold` | Dev split (6,264 rows, 870 customers) | **0.0% user overlap** (Disjoint customers) | Intermediate regularized XGBoost (`depth=4`, $N=180$) | `2b2147fd4057/model_metadata.json` (`auc_cv_group`) |
| **Dashboard Held-Out Test** | `0.7955` | Out-of-Sample Holdout Evaluation | Test split (1,648 rows, 226 customers) | **0.0% user overlap** (Disjoint customers) | Intermediate `dev_pipeline` fitted on `X_dev` only | `2b2147fd4057/model_metadata.json` (`auc_test`) |
| **Active Deployed Binary on Test Set** | **`0.8772`** | Out-of-Sample Test Script on active joblib | Test split (1,648 rows, 226 customers) | **100% test contamination** in training | `artifacts/2b2147fd4057/churn_pipeline.joblib` | Direct execution audit of serialized pipeline |

---

## 3. Deep-Dive Trace of Dashboard Metrics

### 3.1 Held-Out Test ROC-AUC (`0.7955`)
- **Display in Dashboard:**  
  In `LumaWear-Ecommerce/frontend/src/components/ModelHealthDashboard.jsx`:
  - Default state (line 55): `testRocAuc: 0.7955`
  - Metric Card 3 (lines 367–375):
    ```jsx
    <span className="text-[11px] font-semibold text-emerald-900 uppercase block">3. Held-Out Test ROC-AUC</span>
    <span className="text-2xl font-serif font-bold text-emerald-950 block">{model.testRocAuc ?? "Not evaluated"}</span>
    <p className="text-[10px] text-emerald-800 leading-tight">
      Untouched test set: {model.evaluation?.test_rows || 1648} rows, {model.evaluation?.test_customers || 226} customers. PR-AUC: {model.testPrAuc || "0.6150"}.
    </p>
    ```
- **Backend Serving:**  
  `LumaWear-Ecommerce/backend/src/server.js` (line 4026):
  ```javascript
  testRocAuc: m.auc_test ?? 0.7955,
  ```
  It queries FastAPI `GET /model/info` or falls back to reading `ChurnProject/artifacts/2b2147fd4057/model_metadata.json`.
- **Origin in Metadata:**  
  In `ChurnProject/artifacts/2b2147fd4057/model_metadata.json`:
  - Line 16: `"auc_test": 0.7955`
  - Line 54: `"held_out_roc_auc": 0.7955`
  - Associated metrics: `accuracy_test: 0.7882`, `precision_test: 0.6199`, `recall_test: 0.6939`, `f1_test: 0.6548`, `pr_auc_test: 0.615`, `confusion_matrix: {tn: 968, fp: 203, fn: 146, tp: 331}`.
- **Evaluation Code:**  
  In `ChurnProject/backend/trainer.py` (lines 287–290):
  ```python
  y_test_proba = dev_pipeline.predict_proba(X_test)[:, 1]
  result["auc_test"] = round(float(roc_auc_score(y_test, y_test_proba)), 4)
  ```
  The pipeline `dev_pipeline` was fitted strictly on `X_dev` (6,264 rows) and scored on `X_test` (1,648 rows).

### 3.2 Row-Based 5-Fold CV ROC-AUC (`0.8254`)
- **Display in Dashboard:**  
  In `ModelHealthDashboard.jsx`:
  - Default state (line 49): `cvRocAuc: 0.8254`, `cvRocAucStd: 0.0046`
  - Metric Card 2 (lines 356–365):
    ```jsx
    <span className="text-[11px] font-semibold text-stone-500 uppercase block">2. 5-Fold CV ROC-AUC</span>
    <span className="text-2xl font-serif font-bold text-stone-900 block">
      {model.cvRocAuc ? `${model.cvRocAuc}` : "Not evaluated"}
      <span className="text-xs font-mono font-normal text-stone-500 ml-1">±{model.cvRocAucStd || 0}</span>
    </span>
    <p className="text-[10px] text-stone-500 leading-tight">
      Row CV: {model.cvRocAuc} | Group CV: {model.cvGroupRocAuc || "0.7992"} (disjoint customers).
    </p>
    ```
- **Backend Serving:**  
  `server.js` (line 4019): `cvRocAuc: m.auc_cv ?? 0.8254, cvRocAucStd: m.auc_cv_std ?? 0.0046`.
- **Origin in Metadata:**  
  `model_metadata.json`:
  - Line 11: `"auc_cv": 0.8254`
  - Line 12: `"auc_cv_std": 0.0046`
  - Line 67: `"row_cv_roc_auc": "0.8254 +/- 0.0046"`
- **Evaluation Code:**  
  In `trainer.py` (lines 208–216):
  ```python
  skf_cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
  cv_scores_row = cross_val_score(dev_pipeline, X_dev, y_dev, cv=skf_cv, scoring="roc_auc", n_jobs=-1)
  result["auc_cv_row"] = round(float(cv_scores_row.mean()), 4)
  ```

### 3.3 Group-Based 5-Fold CV ROC-AUC (`0.7992`)
- **Display in Dashboard:**  
  In `ModelHealthDashboard.jsx`:
  - Default state (line 51): `cvGroupRocAuc: 0.7992`, `cvGroupRocAucStd: 0.0204`
  - Subtitle on Card 2 (line 363): `Row CV: {model.cvRocAuc} | Group CV: {model.cvGroupRocAuc || "0.7992"} (disjoint customers).`
- **Backend Serving:**  
  `server.js` (line 4021): `cvGroupRocAuc: m.auc_cv_group ?? null, cvGroupRocAucStd: m.auc_cv_group_std ?? null`.
- **Origin in Metadata:**  
  `model_metadata.json`:
  - Line 13: `"auc_cv_group": 0.7992`
  - Line 14: `"auc_cv_group_std": 0.0204`
  - Line 68: `"group_cv_roc_auc": "0.7992 +/- 0.0204"`
- **Evaluation Code:**  
  In `trainer.py` (lines 220–232):
  ```python
  sgkf_cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
  cv_scores_group = cross_val_score(dev_pipeline, X_dev, y_dev, cv=sgkf_cv, groups=groups_dev, scoring="roc_auc", n_jobs=-1)
  result["auc_cv_group"] = round(float(cv_scores_group.mean()), 4)
  result["auc_cv_group_std"] = round(float(cv_scores_group.std()), 4)
  ```

---

## 4. Provenance of Datasets, Splits, Targets, and Artifacts

### 4.1 Training Dataset
- **File:** `ChurnProject/data/lumawear_churn_dataset.csv`
- **Rows:** 7,912 monthly customer snapshots
- **Columns:** 24 columns (20 numeric features, 1 categorical feature `preferred_order_category`, `user_id`, `as_of_date`, `churn`)
- **Unique Customers:** 1,096 distinct `user_id` values (average 7.2 snapshots per customer)
- **Snapshot Dates:** 10 monthly dates (`2025-06-01` to `2026-03-01`)
- **Class Balance:** Churn = 0: 5,489 (69.38%); Churn = 1: 2,423 (30.62%)

### 4.2 Target Definition (`churn`)
- **Definition Source:** `LumaWear-Ecommerce/backend/src/churn/features.js` (function `calculateChurnLabel`) and `CHURN_SYSTEM.md`.
- **Observation Boundary:** Fixed 90-day forward-looking window from `as_of_date` ($90 \times 86,400\text{ seconds}$).
- **Eligibility Pre-Condition:** Customer must have placed at least one successful order on or before `as_of_date` (`hadPriorOrder == true`). Prospective customers with 0 orders are excluded from labeling.
- **Binary Outcome:**
  - `churn = 1`: The customer placed **0 successful orders** during the 90 days following `as_of_date`.
  - `churn = 0`: The customer placed **$\ge 1$ successful orders** during the 90 days following `as_of_date`.
- **Temporal Anti-Leakage Invariant:** Features are computed strictly using events with `timestamp <= as_of_date`. Orders after `as_of_date` are used solely to determine the binary label.

### 4.3 Data Splits
- **Outer Holdout Split:**
  - Evaluated using `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)` on `(X, y, groups=df["user_id"])`.
  - **Development Cohort (`dev_idx`):** 6,264 rows across 870 unique customers (79.2% of data).
  - **Held-Out Test Cohort (`test_idx`):** 1,648 rows across 226 unique customers (20.8% of data).
  - **Customer Overlap:** Exactly 0 overlapping customer IDs.
- **Inner Development Folds:**
  - **Row-Level CV:** `StratifiedKFold(n_splits=5, shuffle=True, random_state=42)` on `X_dev` (6,264 rows).
  - **Group-Level CV:** `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)` on `X_dev` with `groups=groups_dev` (870 customers).

---

## 5. Customer Overlap & Data Leakage Audit

An automated script was executed across the cross-validation and holdout splits to measure the exact customer overlap between training and validation sets.

### Empirical Overlap Results:

```
Row-CV Fold 0: 842 / 843 validation customers (99.88%) exist in training fold!
Row-CV Fold 1: 823 / 828 validation customers (99.40%) exist in training fold!
Row-CV Fold 2: 810 / 815 validation customers (99.39%) exist in training fold!
Row-CV Fold 3: 847 / 850 validation customers (99.65%) exist in training fold!
Row-CV Fold 4: 818 / 820 validation customers (99.76%) exist in training fold!

Group-CV Fold 0: 0 / 226 validation customers (0.00%) exist in training fold! (Zero leakage: True)
Group-CV Fold 1: 0 / 220 validation customers (0.00%) exist in training fold! (Zero leakage: True)
Group-CV Fold 2: 0 / 215 validation customers (0.00%) exist in training fold! (Zero leakage: True)
Group-CV Fold 3: 0 / 220 validation customers (0.00%) exist in training fold! (Zero leakage: True)
Group-CV Fold 4: 0 / 215 validation customers (0.00%) exist in training fold! (Zero leakage: True)

Outer Holdout Split: Dev customers = 870, Test customers = 226, Overlap = 0 (Zero leakage: True)
```

### Analysis:
- **Why Row-Level CV is Artificially Inflated:**  
  Because the dataset is longitudinal panel data with multiple monthly rows per customer, standard random row splitting places different monthly records of the same customer into both the training and validation folds. In over 99.4% of cases, the model had already memorized that customer's static behavioral tendencies (e.g. `preferred_order_category`, `total_spend`, `average_order_value`), artificially inflating the CV ROC-AUC to `0.8254` (and `0.8370` on the unregularized model).
- **Group-Aware CV Reflects True Discrimination:**  
  When partitioned by `user_id`, no customer appears in both sets. The model must predict churn for completely unseen customers, dropping the out-of-fold ROC-AUC from `0.8254` to `0.7992 ± 0.0204`.

---

## 6. Active Production Artifact vs Intermediate Development Model

This is the central finding of the audit:

### The Serialization Sequence in `backend/trainer.py`
In `backend/trainer.py`:
1. **Steps 3–6:** The data is split into `X_dev` (6,264 rows) and `X_test` (1,648 rows). A pipeline `dev_pipeline` is configured, evaluated via CV, fitted on `X_dev`, and evaluated on `X_test`.
2. The results are recorded:
   - `auc_train`: `0.8986`
   - `auc_cv_row`: `0.8254`
   - `auc_cv_group`: `0.7992`
   - `auc_test`: `0.7955`
3. **Step 7 (Final Model Serialization, lines 337–350):**
   ```python
   if fit_scope == "dev":
       final_pipeline = dev_pipeline
   else:
       # Training final production pipeline on FULL cohort
       full_class_weight = _get_scale_pos_weight(float(y.mean()))
       full_xgb_params = xgb_params.copy()
       full_xgb_params["scale_pos_weight"] = full_class_weight

       final_pipeline = Pipeline([
           ("preprocessor", preprocessor),
           ("model", XGBClassifier(**full_xgb_params))
       ])
       final_pipeline.fit(X, y) # FITTED ON ALL 7,912 ROWS!
   ```
4. When `train_lumawear.py` generated `2b2147fd4057`, `fit_scope` was `"full"`. As a result, `final_pipeline.fit(X, y)` was fitted on **all 7,912 rows**, including the 1,648 test rows and all 226 test customers.
5. That retrained `final_pipeline` was saved to `ChurnProject/artifacts/2b2147fd4057/churn_pipeline.joblib`.
6. Meanwhile, `model_metadata.json` retained the `0.7955` metric from `dev_pipeline`.

### Empirical Verification on Active Disk Artifacts:
Evaluating the active serialized file `artifacts/2b2147fd4057/churn_pipeline.joblib` yields:
- **Full Dataset (7,912 rows):** ROC-AUC = **`0.8867`**
- **Dev Split (6,264 rows):** ROC-AUC = **`0.8893`**
- **Test Split (1,648 rows):** ROC-AUC = **`0.8772`** (Accuracy: 80.04%, Precision: 63.65%, Recall: 72.33%, F1: 0.6771)

### Forensic Conclusion:
- The dashboard metrics (`0.7955`, `0.8254`, `0.7992`) do **NOT** measure the generalization performance of the serialized binary `churn_pipeline.joblib` in `2b2147fd4057`.
- The dashboard metrics measure the performance of the **intermediate development model** (`dev_pipeline`).
- The deployed production binary was trained on the test set and has memorized those 1,648 rows, scoring `0.8772`.

---

## 7. Explanation of Earlier Reported ROC-AUC (~0.83)

Across earlier documentation (`TEAMMATE_SIMPLE_PROJECT_EXPLANATION.md`, `PROJECT_FLOW_EXPLANATION_PHASE1_TO_PHASE12.md`, `INTERVIEW_MASTER_PLAYBOOK.md`, `PHASE11_AUDIT.md`, `PHASE14_FINAL_REPORT.md`, `PHASE8_FINAL_REPORT.md`), the model is consistently cited as having an **"ROC-AUC of 0.837"** (or `0.8370 ± 0.0108`).

### Forensic Git History:
Checking Git commit `ebaf573a1796f4175bf49a10bcecef71a6e398fe` (the initial repository commit) reveals the original `artifacts/2b2147fd4057/model_metadata.json`:
```json
{
  "dataset_name": "LumaWear E-Commerce",
  "dataset_hash": "2b2147fd4057",
  "n_rows": 7912,
  "n_features_raw": 21,
  "n_features_post_ohe": 29,
  "churn_rate": 30.62,
  "best_model": "XGBoost",
  "auc_cv": 0.837,
  "auc_cv_std": 0.0108,
  "auc_train": 0.9736,
  "xgb_params": {
    "n_estimators": 300,
    "max_depth": 6,
    "learning_rate": 0.05,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "scale_pos_weight": 2.2654,
    "eval_metric": "logloss",
    "random_state": 42
  }
}
```

### Why the Metric Changed from 0.837 to 0.7955 / 0.8254 / 0.7992:
1. **Severe Model Overfitting in Baseline Model:**
   - The original model had `max_depth: 6` and `n_estimators: 300` with no L1 (`reg_alpha=0`) or L2 (`reg_lambda=1.0`) regularization.
   - It achieved an in-sample training ROC-AUC of **`0.9736`**, indicating massive leaf memorization.
   - Its reported 5-fold cross-validation score was `0.8370 ± 0.0108`.
   - The overfitting gap was `0.9736 - 0.8370 = 0.1366` (13.66 percentage points).
2. **Model Regularization (Phase 3 Audit):**
   - In Phase 3, the hyperparameters were regularized to prevent over-reliance on correlated features:
     - `max_depth` reduced from 6 to 4.
     - `n_estimators` reduced from 300 to 180.
     - Added L1 regularization `reg_alpha = 1.0` and increased L2 regularization `reg_lambda = 3.0`.
     - Set `min_child_weight = 5`.
   - In-sample training ROC-AUC dropped from `0.9736` to `0.8986`.
   - Under row-level cross-validation, the regularized model achieved **`0.8254 ± 0.0046`** (a 46.4% reduction in the overfitting gap).
3. **Introduction of Customer-Grouped Validation:**
   - When customer grouping was evaluated, the true disjoint-customer score was revealed to be **`0.7992 ± 0.0204`**.
4. **Introduction of an Untouched Held-Out Test Cohort:**
   - When the regularized model was evaluated on the 226 unseen customers (1,648 rows), it scored **`0.7955`**.
5. **Lifecycle Divergence in Out-of-Time Testing:**
   - In longitudinal out-of-time testing (documented in `churn_model_scientific_evaluation_report.md`):
     - Known existing customers ($N = 2,565$) score **`0.8201` – `0.8307`** ROC-AUC.
     - Completely new/cold customers ($N = 655$) score **`0.7187` – `0.7331`** ROC-AUC.
   - Early project documentation cited the highest overall CV number (`0.837`) without clarifying that it was inflated by row-level customer overlap and unregularized tree depth.

---

## 8. Verified Facts vs Assumptions

To maintain absolute scientific rigor, the findings are categorized into verified facts and working hypotheses:

### Verified Facts:
1. **`0.7955` Held-Out Test ROC-AUC:** Confirmed by running `roc_auc_score` on `y_test` using predictions from `dev_pipeline` fitted on `X_dev`. Matches `model_metadata.json` line 16 and dashboard card 3.
2. **`0.8254` Row-Level CV ROC-AUC:** Confirmed by running 5-fold `StratifiedKFold` on `X_dev`. Matches `model_metadata.json` line 11 and dashboard card 2.
3. **`0.7992` Group-Level CV ROC-AUC:** Confirmed by running 5-fold `StratifiedGroupKFold` on `X_dev` with `groups=df.iloc[dev_idx]["user_id"]`. Matches `model_metadata.json` line 13 and dashboard card 2 subtitle.
4. **`0.8370` Historical ROC-AUC:** Confirmed in Git commit `ebaf573a` for `artifacts/2b2147fd4057/model_metadata.json` as the 5-fold row CV of the unregularized model (`max_depth=6`, $N=300$).
5. **Customer Leakage in Row CV:** Confirmed that 99.40%–99.88% of validation customers in row CV also exist in the training folds.
6. **Zero Customer Leakage in Group CV and Outer Split:** Confirmed that customer overlap is 0% between folds in `StratifiedGroupKFold`.
7. **Active Model Binary Contamination:** Confirmed by evaluating `artifacts/2b2147fd4057/churn_pipeline.joblib` directly on the 1,648 test rows; it achieves an inflated ROC-AUC of `0.8772`, confirming it was trained on the entire dataset including the test cohort.
8. **Target Definition:** Confirmed from `features.js` that `churn` requires $\ge 1$ prior order on or before `as_of_date` and zero orders in the subsequent 90 days.

### Assumptions & Interpretations:
1. **Developer Intent for Step 7 Retraining:** It is assumed that the original author refitted `final_pipeline` on 100% of the dataset following the standard textbook practice of "maximizing training data for the deployed model" after holding out a test set for validation. While common in competitive machine learning, in production MLOps this creates a mismatch between reported metadata and deployed binary behavior.
2. **Dashboard Copy Intent:** It is assumed that frontend text stating `"Untouched test set: 1,648 rows"` was written to accurately report the evaluation results of the development phase, unaware that the physical binary in `churn_pipeline.joblib` had been retrained on those rows.

---

## 9. Recommendations (Read-Only Advice)

1. **Do Not Alter Displayed Numbers to Artificially Boost Metrics:**  
   The dashboard's held-out ROC-AUC of `0.7955` and Group-CV of `0.7992` are scientifically honest representations of the model's true performance on unseen customers. Do not replace them with the memorized `0.8772` or the leaked `0.837`.
2. **Adopt Leak-Free Serialization in Future Retraining Cycles:**  
   In future model releases, ensure `fit_scope="dev"` is strictly enforced so that `churn_pipeline.joblib` contains weights trained only on `X_dev`. Any model evaluated on a test set must never have seen that test set during weight optimization.
3. **Align Documentation:**  
   Update project documentation (`INTERVIEW_MASTER_PLAYBOOK.md`, `PROJECT_FLOW_EXPLANATION_PHASE1_TO_PHASE12.md`) to reflect the regularized, group-aware reality (`0.7992` Group CV / `0.7955` Held-Out Holdout) rather than the legacy `0.837` row-CV figure.
4. **Preserve Current Production Invariants:**  
   The active production marker remains `2b2147fd4057`. No production files, active model weights, database records, or environment variables have been changed during this audit.
