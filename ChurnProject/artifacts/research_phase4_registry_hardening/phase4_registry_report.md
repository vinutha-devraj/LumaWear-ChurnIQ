# LumaWear-ChurnIQ — Phase 4: Secure Model Registry and Atomic Rollback Report

**Date:** 2026-10-15  
**Role:** Senior Backend Security Engineer & MLOps Specialist  
**Project:** LumaWear-ChurnIQ Customer Churn ML Service  
**Active Production Model:** `2b2147fd4057` (Verified Unchanged)  
**Deliverable Path:** `ChurnProject/artifacts/research_phase4_registry_hardening/phase4_registry_report.md`  

---

## 1. Executive Summary

Phase 4 addressed critical security and operational vulnerabilities identified in the Phase 3 Production Readiness audit (`ChurnProject/artifacts/research_phase3_readiness/phase3_readiness_report.md`). Prior to this phase, model switching was completely unauthenticated, CSV upload endpoints could mutate production state as an undocumented side effect, active model markers were updated prior to candidate validation, and cache reloads suffered from race conditions under concurrent inference requests.

In this phase, we completed a comprehensive hardening of the model registry, lifecycle management, and switching engine:
1. **Implicit Model Switching Removed:** `POST /predict/batch-analyze` and background training tasks score datasets in isolated execution contexts using dedicated `ModelBundle`s without altering the active production model or `active_model.txt`.
2. **Endpoint Hardened with Fail-Closed Authentication:** `POST /model/switch/{model_id}` is now protected by an admin authentication dependency supporting constant-time API token verification and standard-library HS256 JWT validation. The gate fails closed if secrets are unconfigured or if known development-default secrets are detected.
3. **Transactional Model Switching & Atomic Rollback:** Built a two-phase commit switching workflow. The candidate model is verified in an isolated bundle (artifact existence, input schema, output probability range $[0.0, 1.0]$, and TreeSHAP compatibility) before any persistent changes occur. File updates to `active_model.txt` use atomic temp-file replace (`os.replace`), and active in-memory models swap references atomically under an `RLock`, preventing corrupt states or prediction stalls during concurrent traffic.
4. **Safety & Invariance Guarantees:** Candidate B (`candidate_xgb_fe`) was **not** activated. `active_model.txt` remains strictly `2b2147fd4057`. No production artifacts, database records, environment variables, or live customer configurations were altered. All regression suites passed.

---

## 2. Review of Addressed Vulnerabilities & Confirmed Risks

| # | Vulnerability / Risk Identified | Previous Behavior | Phase 4 Hardened Implementation |
|---|---|---|---|
| **1** | **Unauthenticated Model Switch** | `POST /model/switch/{model_id}` accepted any HTTP request without credentials. | Protected by `require_admin_access`. Requires valid `MODEL_REGISTRY_ADMIN_KEY`, `CHURN_ADMIN_TOKEN`, or Bearer JWT with `role == "admin"`. Fails closed (403) if unconfigured. Rejects default insecure secrets. |
| **2** | **Implicit Model Switching via CSV Upload** | `POST /predict/batch-analyze` called `set_active_model()`, silently changing production model to the uploaded CSV's inferred model ID. | Decoupled completely. Batch analysis instantiates an isolated `ModelBundle` from the requested or fallback model directory, scores rows, and never mutates global state. |
| **3** | **Non-Transactional Disk Writes** | `set_active_model` directly overwrote `active_model.txt` before verifying if candidate artifacts were valid or readable. | Two-phase transaction: candidate is loaded and verified in memory first. Disk update writes to `.active_model_<uuid>.tmp`, flushes/fsyncs, then calls atomic `os.replace`. |
| **4** | **Unsynchronized Cache Reloads** | `reload_artifacts` emptied the global cache (`_artifacts = {}`) before loading new files, causing concurrent inference requests to fail with 500. | Introduced immutable `ModelBundle` pattern and `_bundle_lock` (`threading.RLock`). Readers hold a stable reference to the current bundle. Swapping is an instantaneous pointer update. |
| **5** | **Path Traversal via Model ID** | Arbitrary path strings (e.g., `../../etc`) could be passed to `/model/switch/{model_id}`. | Added `sanitize_model_id()` rejecting path separators (`/`, `\`), `..`, null bytes, and non-alphanumeric identifiers, validating canonical paths within `ARTIFACTS_BASE`. Returns 400 Bad Request. |
| **6** | **Candidate B Feature Mismatch** | Candidate B expects 29 raw features, while current Node live extractor emits 21 raw features. | Candidate B remains inactive. Validation rules enforce schema compatibility; Candidate B cannot be activated until client schema migration is complete. |

---

## 3. Architecture & Implementation Details

### 3.1. Zero-Dependency Security Module (`ChurnProject/backend/security.py`)
To prevent fragile external dependency chains (such as native cryptographic library mismatches across Windows, Render, and Alpine Linux containers), authentication was implemented using Python's standard library (`hmac`, `hashlib`, `base64`, `json`, `secrets`):
- **Constant-Time Verification:** Uses `hmac.compare_digest` to prevent timing attacks against API keys and bearer tokens.
- **Standards-Compliant HS256 JWT Engine:** Implements Base64URL encoding/decoding, header verification (`alg == "HS256"`, `typ == "JWT"`), expiration validation (`exp`), and cryptographic HMAC-SHA256 signature verification.
- **Fail-Closed Architecture:** If no admin secret (`MODEL_REGISTRY_ADMIN_KEY`, `CHURN_ADMIN_TOKEN`, `JWT_ACCESS_SECRET`, `JWT_SECRET`) is configured in the environment, or if only known insecure placeholder values (e.g. `"secret"`, `"development_secret"`, `"changeme"`, `"your-jwt-secret"`) are present, the endpoint rejects requests with `403 Forbidden ("Model registry admin authentication is not configured...")`.
- **Role Enforcement:** Rejects non-admin JWTs (`role != "admin"`) with `403 Forbidden`.

### 3.2. Atomic File Operations & Path Sanitization (`ChurnProject/utils/config.py`)
- **`sanitize_model_id(model_id: str) -> str`:**
  - Enforces regex `^[a-zA-Z0-9_-]+$`.
  - Rejects `..`, path separators, and null bytes.
  - Resolves `os.path.realpath` and verifies that the directory resides strictly within `ARTIFACTS_BASE`.
- **`set_active_model(model_id: str) -> None`:**
  - Writes model ID to a temporary file `.active_model_<uuid>.tmp` directly in `ARTIFACTS_BASE` (ensuring same filesystem/volume on Windows and POSIX).
  - Forces physical flush and OS-level sync via `temp_file.flush()` and `os.fsync(temp_file.fileno())`.
  - Replaces `active_model.txt` using `os.replace()`, guaranteeing atomic rename without partial write windows.

### 3.3. Thread-Safe Model Bundle & Transactional Switching (`ChurnProject/backend/predictor.py`)
- **`ModelBundle` Dataclass:**
  ```python
  @dataclass
  class ModelBundle:
      model_id: str
      pipeline: Any
      explainer: Any
      schema: Dict[str, Any]
      feature_order: List[str]
      metadata: Dict[str, Any]
      expected_raw_features: List[str]
      raw_to_encoded_mapping: Dict[str, Any]
  ```
- **Validation Engine (`validate_model_candidate(model_id)`):**
  1. Verifies existence of all 6 required artifact files (`churn_pipeline.joblib`, `shap_explainer.joblib`, `schema.json`, `model_metadata.json`, `feature_importance.json`, `customer_risk_profile.json`).
  2. Loads candidate into an isolated, detached `ModelBundle`.
  3. Verifies schema integrity: checks for `features`, `feature_order`, `numeric_features`, and `categorical_features`.
  4. Runs synthetic inference verification: passes a zeroed/default row through `pipeline.predict_proba()` and confirms output is float in $[0.0, 1.0]$.
  5. Validates TreeSHAP explainer compatibility: verifies output dimensions against encoded feature space.
- **Atomic Pointer Swap (`switch_model_transactional(model_id)`):**
  - Validation occurs completely prior to acquiring the bundle lock or modifying disk.
  - Only after candidate validation succeeds is `set_active_model(model_id)` invoked.
  - Inside `with _bundle_lock:`, the active bundle pointer is swapped: `_active_bundle = candidate_bundle`.
  - If validation fails, `active_model.txt` is untouched, the previous `ModelBundle` continues serving inference without interruption, and a descriptive `ValueError` or `FileNotFoundError` is raised.

### 3.4. Decoupled Scoring Endpoints (`ChurnProject/backend/main.py`)
- **Batch CSV Analysis (`/predict/batch-analyze`):**
  - Removed all calls to `set_active_model` and `reload_artifacts`.
  - Loads an isolated `ModelBundle` for scoring the uploaded dataset without altering `_active_bundle` or `active_model.txt`.
- **Secured Switch Route (`/model/switch/{model_id}`):**
  - Protected with `Depends(require_admin_access)`.
  - Mapped exceptions: `FileNotFoundError` $\rightarrow$ `404 Not Found`, invalid path/traversal `ValueError` $\rightarrow$ `400 Bad Request`, candidate validation error $\rightarrow$ `422 Unprocessable Entity`.
- **Backward Compatibility Preserved:**
  - Prediction routes (`/predict`, `/predict/live`, `/predict/batch`) remain unauthenticated and retain identical JSON response contracts (`user_id`, `churn_risk_score`, `risk_tier`, `explanation`, `latency_ms`).

---

## 4. Test Suites & Verification Results

### 4.1. Registry Security & Rollback Suite (`ChurnProject/test_secure_registry_rollback.py`)
A comprehensive, isolated test suite was executed against the secured endpoints and transactional switching engine:

```
test_01_switch_unauthenticated_fails_401 ... ok
test_02_switch_unconfigured_auth_fails_closed_403 ... ok
test_03_switch_insecure_default_secret_rejected_403 ... ok
test_04_switch_non_admin_token_rejected_403 ... ok
test_05_switch_expired_or_forged_token_rejected_403 ... ok
test_06_switch_path_traversal_rejected_400 ... ok
test_07_switch_unknown_model_returns_404 ... ok
test_08_csv_batch_analyze_never_modifies_active_model ... ok
test_09_switch_corrupted_model_rejected_and_rolls_back ... ok
test_10_switch_transactional_success_and_rollback ... ok
test_11_concurrent_predictions_during_switch_never_encounter_empty_cache ... ok
test_12_existing_prediction_contracts_unchanged ... ok

----------------------------------------------------------------------
Ran 12 tests in 3.490s
OK
```

**Key Verification Outcomes:**
- **Zero Race Conditions:** 25 concurrent prediction threads executing during simulated artifact reloads and candidate switches completed with 0 errors and valid predictions.
- **Safe Rollback:** Corrupted candidate injection into a temporary test artifact directory failed validation at phase 1; the previous model and active marker remained untouched.
- **CSV Isolation:** Uploading and analyzing CSV batches left `active_model.txt` verified identical before and after invocation.

### 4.2. Python Prediction & Resilience Suites
- **Inference Regression (`test_inference.py`):** 9/9 tests passed (validating live prediction, single prediction, TreeSHAP explainer features, batch processing, and 4-tier risk classification).
- **Security & Resilience (`test_resilience_security.py`):** 8/8 tests passed (unknown customer 404, missing user ID 422, sparse feature payloads, unobserved categories, boundary conditions).
- **Candidate Compatibility (`test_candidate_fe_compatibility.py`):** 7/7 tests passed (isolated Candidate B artifact loading, TreeSHAP explanations, 29-feature schema).
- **Feature Parity (`test_feature_parity.py`):** 7/7 tests passed (engineered feature calculations across Python and Node.js match to $10^{-6}$ precision).

### 4.3. Node.js Regression Suite
- **Executed:** `node --test src/churn/featuresEngineered.test.js src/churn/features.test.js src/churn/dataset.test.js src/churn/customer360Regression.test.js src/churn/unsubscribeToken.test.js`
- **Result:** **67/67 PASSED (0 failures, 24.89s)**.
- Verified: 21-raw-feature extraction, engineered feature mathematical invariants, zero future leakage, customer spend isolation, production secret validation, RFC 8058 one-click unsubscribe, and customer 360 regression bounds.

### 4.4. Code Quality & Formatting
- **`git diff --check ChurnProject/backend ChurnProject/utils`:** Exit code 0, clean, no trailing whitespace or syntax errors.

---

## 5. Active Production State Verification

Prior to concluding Phase 4, the production state was formally audited:

| Component | Target Invariant | Actual Verified State | Status |
|---|---|---|---|
| Active Model Marker | Must be `2b2147fd4057` | `ChurnProject/artifacts/active_model.txt` contains `2b2147fd4057` | **VERIFIED** |
| Production Artifacts | No production artifacts modified | `artifacts/2b2147fd4057/` intact and unmodified | **VERIFIED** |
| Candidate B Status | Must NOT be activated | `candidate_xgb_fe` remains isolated in development | **VERIFIED** |
| Database & Customer Data | No MongoDB modifications | 0 database calls made during testing | **VERIFIED** |
| Git & Remote State | No commit, no push | Local workspace preserved; working tree uncommitted | **VERIFIED** |
| Secrets Exposure | No plaintext secrets logged | Stdlib HMAC constant-time matching; zero secrets printed | **VERIFIED** |

---

## 6. Remaining Risks & Pre-Deployment Checklist

Before Candidate B or any future candidate model can be activated in production, the following remaining items must be completed:

1. **Feature Count Mismatch on Live Inference:**
   - Candidate B (`candidate_xgb_fe`) requires **29 raw features**.
   - `LumaWear-Ecommerce/backend/src/churn/extractSingleCustomer.js` currently extracts **21 raw features**.
   - **Requirement:** Node.js live extraction must be updated to use `featuresEngineered.js` (ALL_FEATURE_NAMES_V2) before activating Candidate B.
2. **Production Secret Provisioning:**
   - On the Render hosting platform, administrators must configure `MODEL_REGISTRY_ADMIN_KEY` or `CHURN_ADMIN_TOKEN` with a cryptographically secure random string ($\ge 32$ bytes).
   - If using JWTs, `JWT_ACCESS_SECRET` or `JWT_SECRET` must be set, and only tokens with `role == "admin"` will be permitted to trigger switches.
3. **Legacy Scikit-Learn Pickle Warning:**
   - The original production artifact `2b2147fd4057` was serialized with scikit-learn 1.4.2, whereas Python 3.12 runs scikit-learn 1.6.1.
   - While backward-compatible, models should be saved in ONNX or native JSON booster formats in future training cycles.

---

## 7. Formal Recommendation: GO / NO-GO

- **Hardened Model Registry Architecture:** **GO**  
  The implementation of fail-closed administrative authentication, atomic disk replacement, thread-safe bundle reference swapping, isolated candidate validation, and CSV endpoint decoupling is completely sound, backward-compatible, and thoroughly verified.
- **Candidate B Activation:** **NO-GO**  
  Activation of Candidate B (`candidate_xgb_fe`) must remain blocked until the Node.js live inference extractor is migrated to provide the 29 required input features. The active production model remains pinned to `2b2147fd4057`.
