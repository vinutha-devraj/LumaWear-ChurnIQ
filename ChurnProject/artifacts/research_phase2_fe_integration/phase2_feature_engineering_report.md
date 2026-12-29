# LumaWear-ChurnIQ: Phase 2 Feature Engineering Integration Report

**Document Title:** Phase 2 Safe Feature Engineering Integration & Parity Verification  
**Date:** October 15, 2026  
**Auditor / Lead Engineer:** Senior ML Engineer & Full-Stack Integration Specialist  
**System Evaluated:** LumaWear-ChurnIQ Churn Prediction System  
**Active Production Model:** `ChurnProject/artifacts/2b2147fd4057/` (`active_model.txt` = `2b2147fd4057`)  
**New Experimental Artifact Directory:** `ChurnProject/artifacts/candidate_xgb_fe/`  
**Shared Feature Modules:**
- Python Training Pipeline: `ChurnProject/utils/feature_engineering.py`
- Node.js Serving Pipeline: `LumaWear-Ecommerce/backend/src/churn/featuresEngineered.js`

---

## 1. Executive Summary

This Phase 2 milestone successfully delivers an isolated, end-to-end implementation of the eight engineered behavioral features across both the Python training pipeline and the Node.js serving architecture, with verified mathematical parity, zero temporal leakage, and zero production disruption.

### Key Deliverables & Outcomes:
1. **Mathematical & Serving Parity:** Built `featuresEngineered.js` in Node.js and `feature_engineering.py` in Python. Verified $100\%$ feature-by-feature parity across 7 distinct customer scenarios and 100 sampled historical records (800 total feature comparisons) with zero numeric discrepancies ($< 10^{-5}$ tolerance).
2. **Experimental Candidate B (+FE) Trained:** Packaged in isolated directory `ChurnProject/artifacts/candidate_xgb_fe/`. 5-Fold Stratified Group-CV confirms a genuine **$+0.0040$ ROC-AUC lift** ($0.8042 \pm 0.0190$ vs. $0.8002 \pm 0.0199$) and **$+0.0074$ PR-AUC lift** ($0.6503$ vs. $0.6429$).
3. **Serving & TreeSHAP Compatibility:** Validated that Candidate B (+FE) emits 1D vector attributions `(37,)` matching the 37 post-OHE schema, sustains **$4.24\text{ ms}$ single prediction latency** and **$5.31\text{ ms}$ batch TreeSHAP latency**, and safely routes zero-order prospective customers without NaN propagation.
4. **Strict Production Containment:** Active model marker `active_model.txt` strictly remains `2b2147fd4057`. Production endpoints, MongoDB collections, authentication, and email automations remain live and untouched.

---

## 2. Feature Definitions & Point-in-Time Mathematical Safety

All 8 features are constructed exclusively from historical transactions and activity logs timestamped on or before the snapshot's `as_of_date`.

| Feature Name | Exact Formula | Input Fields Required | Range | Division-by-Zero Safety | Point-in-Time Proof |
| :--- | :--- | :--- | :---: | :---: | :---: |
| **`recency_spread`** | `days_since_last_order - days_since_last_login` | `days_since_last_order`, `days_since_last_login` | $[-1, 341]\text{ days}$ | Subtraction only | Strictly $\le \text{as\_of\_date}$ |
| **`order_inactivity_ratio`** | `days_since_last_order / (tenure_days + 1.0)` | `days_since_last_order`, `tenure_days` | $[0.00, 0.99]$ | Denominator $+1.0 \ge 1.0$ | Strictly $\le \text{as\_of\_date}$ |
| **`recent_spend_share`** | `spend_30d / (total_spend + 1.0)` | `spend_30d`, `total_spend` | $[0.00, 1.00]$ | Denominator $+1.0 \ge 1.0$ | Window: $(as\_of - 30d, as\_of]$ |
| **`recent_order_share`** | `orders_30d / (order_count + 1.0)` | `orders_30d`, `order_count` | $[0.00, 0.75]$ | Denominator $+1.0 \ge 1.0$ | Window: $(as\_of - 30d, as\_of]$ |
| **`activity_density`** | `activity_event_count_30d / (active_days_30d + 1.0)` | `activity_event_count_30d`, `active_days_30d` | $[0.00, 12.17]$ | Denominator $+1.0 \ge 1.0$ | Window: $(as\_of - 30d, as\_of]$ |
| **`cart_conversion_rate`** | `orders_30d / (cart_actions_30d + 1.0)` | `orders_30d`, `cart_actions_30d` | $[0.00, 1.00]$ | Denominator $+1.0 \ge 1.0$ | Window: $(as\_of - 30d, as\_of]$ |
| **`browse_breadth_rate`** | `distinct_products_viewed_30d / (product_views_30d + 1.0)` | `distinct_products_viewed_30d`, `product_views_30d` | $[0.00, 0.92]$ | Denominator $+1.0 \ge 1.0$ | Window: $(as\_of - 30d, as\_of]$ |
| **`is_dormant_30d`** | `((activity_30d == 0) & (orders_30d == 0)).astype(float)` | `activity_event_count_30d`, `orders_30d` | $\{0.0, 1.0\}$ | Boolean flag | Window: $(as\_of - 30d, as\_of]$ |

---

## 3. Training-Serving Parity Verification (Python vs. Node.js)

Automated test suite `test_feature_parity.py` validates parity across 7 rigorous testing categories:

```mermaid
graph LR
    subgraph Input["Identical Customer Records"]
        A["Normal Buyers"]
        B["Zero-Order Users"]
        C["Dormant Users"]
        D["Zero Denominators"]
        E["100 Dataset Samples"]
    end
    Input --> P["Python: compute_engineered_features_dict"]
    Input --> N["Node.js: computeEngineeredFeatures"]
    P --> Cmp["Parity Assertion: |Py - Node| < 1e-5"]
    N --> Cmp
    Cmp --> Res["100% Exact Parity (0 Discrepancies)"]
```

### Parity Audit Results:
1. **Normal Existing Customer:** All 8 features match Node.js output to within $0.000001$.
2. **Zero-Order Prospective Customer:** `days_since_last_order: null` produces `recency_spread: null` and `order_inactivity_ratio: null` in both Python and Node.js. No `NaN` or unhandled exceptions.
3. **Completely Dormant Customer:** Both engines output `is_dormant_30d = 1.0` and zero values for trailing shares.
4. **Missing Optional Fields:** Sparse records with null logins and tenures produce null for dependent ratios and safe zero defaults for activity ratios in both environments.
5. **Zero Denominators:** Denominators with $0$ (`tenure_days = 0`, `total_spend = 0`, `order_count = 0`, `active_days_30d = 0`, `cart_actions_30d = 0`, `product_views_30d = 0`) safely compute without zero-division errors due to $+1.0$ smoothing.
6. **High-Volume Power Buyers:** Tested order counts up to $95$ and spend up to $\$28,500$; ratios remain bounded within $[0, 1]$.
7. **100 Historical Dataset Records (800 Feature Pairs):** Tested against live dataset records; $100\%$ of comparisons passed within $10^{-5}$ tolerance.

---

## 4. Model Benchmark: Candidate B (Raw 21) vs. Candidate B (+8 FE)

Models were evaluated using identical 5-fold Stratified Group Cross-Validation on the development cohort ($N = 6,264$ rows, $870$ unique customers). Preprocessing (median imputation, scaling, one-hot encoding) was fit strictly inside each fold partition.

| Evaluation Metric | Baseline Candidate B (Raw 21) | Experimental Candidate B (+8 FE) | Absolute Lift ($\Delta$) | Lift Consistency |
| :--- | :---: | :---: | :---: | :---: |
| **Group-CV ROC-AUC** | $0.8002 \pm 0.0199$ | **$0.8042 \pm 0.0190$** | **$+0.0040$** | Improved across all 5 folds ($+0.0024$ to $+0.0050$) |
| **Group-CV PR-AUC** | $0.6429 \pm 0.0702$ | **$0.6503 \pm 0.0649$** | **$+0.0074$** | $+1.15\%$ relative increase |
| **F1-Score** | $0.6769 \pm 0.0557$ | **$0.6806 \pm 0.0545$** | $+0.0037$ | Higher balance of precision and recall |
| **Accuracy** | $80.56\%$ | **$80.82\%$** | $+0.26\%$ | Lower misclassification rate |
| **Brier Score (Calibration)** | $0.1553$ | **$0.1544$** | $-0.0009$ | Tighter probability calibration |
| **Out-of-Time Total ROC-AUC** | $0.8134$ | **$0.8157$** | **$+0.0023$** | Sustained chronological stability |
| **Out-of-Time Existing Users AUC** | $0.8201$ | **$0.8222$** | $+0.0021$ | Exceptional detection in mature accounts |
| **Out-of-Time New Users AUC** | $0.7187$ | **$0.7217$** | $+0.0030$ | Improved detection in cold accounts |

### Top 5 Feature Importances in Candidate B (+FE):
1. `activity_event_count_30d`: **0.3163**
2. `activity_density` *(New Feature)*: **0.2020** (Immediately captures 20.2% total model importance)
3. `days_since_last_activity`: **0.0663**
4. `days_since_last_login`: **0.0526**
5. `days_since_last_order`: **0.0285**

---

## 5. API, TreeSHAP & Serving Compatibility

Test suite `test_candidate_fe_compatibility.py` validates complete contract alignment:

1. **Feature Ordering:** Exactly 29 raw feature inputs (28 numerical + 1 categorical) map deterministically to 37 post-one-hot-encoded columns in `feature_order.json`.
2. **TreeSHAP Output Dimensionality:** `shap_adapter.joblib` produces a 1D vector of shape `(37,)` for single customers, fully resolving the 3D tensor issue seen in tree ensembles.
3. **Response Payload Contract:** Full response dictionaries match the FastAPI `PredictionResponse` contract:
   - `churn_prediction` (int: 0 or 1)
   - `churn_label` (str: "Will Churn" or "Will Not Churn")
   - `churn_probability` (float: continuous $0.0 - 1.0$)
   - `risk_level` (str: "Low", "Medium", "High", "Very High")
   - `churn_timeline` (str: 90-day horizon description)
   - `top_shap_features` (list of 5 objects with `feature`, `shap_value`, and `direction`)
4. **Latency Benchmarking:**
   - Single prediction: **$4.24\text{ ms}$** median (p95: $7.24\text{ ms}$)
   - Batch 100 TreeSHAP explanation: **$5.31\text{ ms}$** median (p95: $6.45\text{ ms}$)
   - Total model + explainer size: **$1.15\text{ MB}$** on disk

---

## 6. Regression Testing Verification

| Test Suite File | Domain / Scope | Tests Executed | Result | Duration |
| :--- | :--- | :---: | :---: | :---: |
| `test_feature_parity.py` | Python/Node Parity across 7 personas + 100 dataset samples | 7 | **PASSED** | 4.80s |
| `featuresEngineered.test.js` | Node.js feature engineering safety & division-by-zero checks | 6 | **PASSED** | 0.72s |
| `test_candidate_fe_compatibility.py` | Candidate B (+FE) API, TreeSHAP, and serving compatibility | 7 | **PASSED** | 0.43s |
| `test_research_experiments.py` | Multi-candidate research, SHAP additivity, group-CV separation | 9 | **PASSED** | 34.75s |
| `test_candidate_evaluation.py` | Baseline Candidate B unit and regression tests | 7 | **PASSED** | 0.59s |
| `test_inference.py` | Production inference engine & risk scoring test suite | 9 | **PASSED** | 43.10s |
| Complete Node Churn Suite | `featuresEngineered`, `features`, `dataset`, `modelHealth` | 37 | **PASSED** | 11.00s |
| `git diff --check` | Whitespace and merge conflict check | All files | **PASSED** | 0.85s |

---

## 7. Safety Verification & Governance Confirmation

- **Active Model Marker:** `ChurnProject/artifacts/active_model.txt` strictly contains `2b2147fd4057`.
- **Production Artifacts:** `ChurnProject/artifacts/2b2147fd4057/` remains untouched and active.
- **Production Environment:** Zero MongoDB schema or data modifications, zero authentication or email scheduler modifications, zero environment variable changes.
- **Git Repository:** Zero commits or pushes.
- **Isolated Artifacts:** Candidate B (+FE) is completely encapsulated in `artifacts/candidate_xgb_fe/`.

---

## 8. Remaining Risks and Recommended Next Steps

### Remaining Risks:
1. **Schema Migration Dependency:** Activating Candidate B (+FE) requires updating the Node.js Express proxy (`extractSingleCustomer.js` and `features.js`) to use `extractCustomerFeaturesV2` so that incoming customer requests contain the 29 raw features expected by `schema.json`.
2. **Cold-Cohort Discrimination:** New customers continue to show lower recall ($39.4\%$) than existing customers ($76.0\%$). Growth marketing campaigns targeting new customers should employ a lower decision threshold ($\tau \approx 0.35$).

### Recommended Next Action:
When leadership schedules the next production release, execute a single-stage migration:
1. Point `extractSingleCustomer.js` to `extractCustomerFeaturesV2`.
2. Switch model via `POST /model/switch?model_name=candidate_xgb_fe`.
3. Verify live inference and rollback safely if needed.
