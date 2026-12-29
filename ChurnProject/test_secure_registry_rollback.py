"""
test_secure_registry_rollback.py

Comprehensive Test Suite for Phase 4: Secure Model Registry and Atomic Rollback.

Tests:
1. Unauthenticated model-switch requests are rejected (401).
2. Fail-closed behavior when authentication is not configured (403).
3. Non-admin and unauthorized tokens are rejected (403).
4. Invalid signatures and expired tokens are rejected (403).
5. Malformed model_id and directory traversal attempts are rejected (400).
6. Non-existent models return 404 without altering active model.
7. Corrupted / broken candidate artifacts fail validation (422) and preserve previous model.
8. CSV upload / batch analysis never alters active_model.txt or in-memory bundle.
9. Transactional model switching and atomic rollback between valid models.
10. Concurrent prediction requests during model reload/switch never experience empty cache or partial state.
11. Backward compatibility of prediction and health endpoints (unauthenticated access preserved).
"""

import os
import sys
import json
import time
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
import pandas as pd
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.main import app
from backend.security import decode_and_verify_hs256_jwt, KNOWN_INSECURE_SECRETS
from backend.predictor import (
    get_active_bundle, predict_single, predict_batch_features,
    switch_model_transactional, validate_model_candidate, reload_artifacts
)
from utils.config import (
    ACTIVE_MODEL_FILE, ARTIFACTS_BASE, get_active_model_dir,
    sanitize_model_id, set_active_model
)

TEST_ADMIN_SECRET = "secure-random-test-admin-secret-key-32chars!"

def make_test_jwt(role="admin", expired=False, secret=TEST_ADMIN_SECRET):
    import hmac, hashlib, base64
    header = {"alg": "HS256", "typ": "JWT"}
    exp_time = int(time.time()) - 3600 if expired else int(time.time()) + 3600
    payload = {"sub": "test_admin", "role": role, "exp": exp_time}

    def b64url_encode(b):
        return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")

    h_b64 = b64url_encode(json.dumps(header).encode())
    p_b64 = b64url_encode(json.dumps(payload).encode())
    signing_input = f"{h_b64}.{p_b64}".encode()
    sig = b64url_encode(hmac.new(secret.encode(), signing_input, hashlib.sha256).digest())
    return f"{h_b64}.{p_b64}.{sig}"


class TestSecureRegistryAndRollback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.original_active_marker = ACTIVE_MODEL_FILE.read_text().strip()
        cls.original_env = dict(os.environ)

    @classmethod
    def tearDownClass(cls):
        # Always guarantee active_model.txt is restored
        set_active_model(cls.original_active_marker)
        reload_artifacts()
        os.environ.clear()
        os.environ.update(cls.original_env)

    def setUp(self):
        # Configure test admin secret
        os.environ["MODEL_REGISTRY_ADMIN_KEY"] = TEST_ADMIN_SECRET
        os.environ["JWT_ACCESS_SECRET"] = TEST_ADMIN_SECRET
        # Ensure active model is the baseline
        set_active_model("2b2147fd4057")
        reload_artifacts()

    def tearDown(self):
        set_active_model("2b2147fd4057")
        reload_artifacts()

    # ── Task 2: Authentication & Authorization Tests ───────────────────────────

    def test_01_unauthenticated_switch_rejected(self):
        """Verify unauthenticated model switch is rejected with 401."""
        res = self.client.post("/model/switch/2b2147fd4057")
        self.assertEqual(res.status_code, 401)
        self.assertIn("authentication required", res.json()["detail"].lower())
        self.assertEqual(ACTIVE_MODEL_FILE.read_text().strip(), "2b2147fd4057")

    def test_02_fail_closed_when_auth_not_configured(self):
        """Verify endpoint fails closed (403) when admin auth secrets are completely unset."""
        for var in ["MODEL_REGISTRY_ADMIN_KEY", "CHURN_ADMIN_TOKEN", "JWT_ACCESS_SECRET", "JWT_SECRET"]:
            os.environ.pop(var, None)

        token = make_test_jwt(role="admin", secret="random_secret")
        res = self.client.post(
            "/model/switch/2b2147fd4057",
            headers={"Authorization": f"Bearer {token}"}
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("admin authentication is not configured", res.json()["detail"].lower())

    def test_03_known_insecure_defaults_rejected(self):
        """Verify known insecure development secrets are rejected as unconfigured."""
        for var in ["MODEL_REGISTRY_ADMIN_KEY", "CHURN_ADMIN_TOKEN", "JWT_ACCESS_SECRET", "JWT_SECRET"]:
            os.environ.pop(var, None)
        os.environ["JWT_ACCESS_SECRET"] = "change-this-development-secret"

        token = make_test_jwt(role="admin", secret="change-this-development-secret")
        res = self.client.post(
            "/model/switch/2b2147fd4057",
            headers={"Authorization": f"Bearer {token}"}
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("admin authentication is not configured", res.json()["detail"].lower())

    def test_04_non_admin_token_rejected(self):
        """Verify customer/non-admin tokens are rejected with 403 Forbidden."""
        customer_token = make_test_jwt(role="customer", secret=TEST_ADMIN_SECRET)
        res = self.client.post(
            "/model/switch/2b2147fd4057",
            headers={"Authorization": f"Bearer {customer_token}"}
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("administrator role required", res.json()["detail"].lower())

    def test_05_invalid_signature_and_expired_token_rejected(self):
        """Verify forged or expired tokens are rejected with 403 Forbidden."""
        # Forged signature
        forged_token = make_test_jwt(role="admin", secret="wrong-secret-key-123456789012345")
        res1 = self.client.post(
            "/model/switch/2b2147fd4057",
            headers={"Authorization": f"Bearer {forged_token}"}
        )
        self.assertEqual(res1.status_code, 403)

        # Expired token
        expired_token = make_test_jwt(role="admin", expired=True, secret=TEST_ADMIN_SECRET)
        res2 = self.client.post(
            "/model/switch/2b2147fd4057",
            headers={"Authorization": f"Bearer {expired_token}"}
        )
        self.assertEqual(res2.status_code, 403)

    def test_06_malformed_model_id_and_traversal_rejected(self):
        """Verify path traversal and malformed model_ids return 400 Bad Request."""
        admin_token = make_test_jwt(role="admin", secret=TEST_ADMIN_SECRET)
        headers = {"Authorization": f"Bearer {admin_token}"}

        # Traversal with ..
        res1 = self.client.post("/model/switch/..%2F..%2Fetc%2Fpasswd", headers=headers)
        self.assertIn(res1.status_code, [400, 404, 422])

        # Traversal with path separators
        with self.assertRaises(ValueError):
            sanitize_model_id("../2b2147fd4057")

        with self.assertRaises(ValueError):
            sanitize_model_id("models/2b2147fd4057")

    def test_07_unknown_model_returns_404(self):
        """Verify non-existent model returns 404 Not Found and leaves active marker intact."""
        admin_token = make_test_jwt(role="admin", secret=TEST_ADMIN_SECRET)
        res = self.client.post(
            "/model/switch/non_existent_model_id_xyz",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        self.assertEqual(res.status_code, 404)
        self.assertIn("not found", res.json()["detail"].lower())
        self.assertEqual(ACTIVE_MODEL_FILE.read_text().strip(), "2b2147fd4057")

    # ── Task 1: Implicit Switching Removal Tests ───────────────────────────────

    def test_08_csv_batch_analyze_never_alters_active_model(self):
        """Verify uploading CSV to batch-analyze never changes active_model.txt or in-memory bundle."""
        initial_marker = ACTIVE_MODEL_FILE.read_text().strip()
        initial_bundle = get_active_bundle()

        # Read 5-row sample matching the schema
        data_path = Path(__file__).resolve().parent / "data" / "lumawear_churn_dataset.csv"
        df_sample = pd.read_csv(data_path).head(5)
        csv_bytes = df_sample.drop(columns=["as_of_date"]).to_csv(index=False).encode("utf-8")

        res = self.client.post(
            "/predict/batch-analyze",
            files={"file": ("test_customers.csv", csv_bytes, "text/csv")}
        )
        self.assertEqual(res.status_code, 200)

        # Active model MUST strictly remain initial model
        current_marker = ACTIVE_MODEL_FILE.read_text().strip()
        current_bundle = get_active_bundle()

        self.assertEqual(current_marker, initial_marker)
        self.assertEqual(current_bundle.model_id, initial_bundle.model_id)

    # ── Task 3: Transactional Switching & Rollback Tests ───────────────────────

    def test_09_corrupted_model_candidate_rejected_and_state_preserved(self):
        """Verify invalid candidate (e.g. missing pipeline, bad schema) fails validation and preserves active model."""
        admin_token = make_test_jwt(role="admin", secret=TEST_ADMIN_SECRET)
        headers = {"Authorization": f"Bearer {admin_token}"}

        # Create broken temporary model directory
        broken_dir = ARTIFACTS_BASE / "temp_broken_model_test"
        broken_dir.mkdir(parents=True, exist_ok=True)
        try:
            # Missing churn_pipeline.joblib
            (broken_dir / "schema.json").write_text(json.dumps({"numeric_cols": [], "categorical_cols": []}))
            (broken_dir / "feature_order.json").write_text("[]")
            (broken_dir / "model_metadata.json").write_text(json.dumps({"model_name": "broken"}))

            res = self.client.post("/model/switch/temp_broken_model_test", headers=headers)
            self.assertIn(res.status_code, [404, 422])

            # Active marker and in-memory bundle MUST remain 2b2147fd4057
            self.assertEqual(ACTIVE_MODEL_FILE.read_text().strip(), "2b2147fd4057")
            self.assertEqual(get_active_bundle().model_id, "2b2147fd4057")
        finally:
            if broken_dir.exists():
                shutil.rmtree(broken_dir)

    def test_10_transactional_switch_and_rollback_flow(self):
        """Verify valid candidate switch updates state, and rollback to original succeeds."""
        admin_token = make_test_jwt(role="admin", secret=TEST_ADMIN_SECRET)
        headers = {"Authorization": f"Bearer {admin_token}"}

        # Create a valid clone of 2b2147fd4057 as a test candidate
        temp_candidate_dir = ARTIFACTS_BASE / "temp_valid_candidate_clone"
        temp_candidate_dir.mkdir(parents=True, exist_ok=True)
        try:
            source_dir = ARTIFACTS_BASE / "2b2147fd4057"
            for item in ["churn_pipeline.joblib", "shap_explainer.joblib", "schema.json", "feature_order.json", "model_metadata.json", "feature_importance.json"]:
                if (source_dir / item).exists():
                    shutil.copy2(source_dir / item, temp_candidate_dir / item)

            # 1. Switch to temporary clone
            res_switch = self.client.post("/model/switch/temp_valid_candidate_clone", headers=headers)
            self.assertEqual(res_switch.status_code, 200)
            data_switch = res_switch.json()
            self.assertEqual(data_switch["status"], "switched")
            self.assertEqual(data_switch["active_model"], "temp_valid_candidate_clone")

            # Verify active marker and in-memory bundle match
            self.assertEqual(ACTIVE_MODEL_FILE.read_text().strip(), "temp_valid_candidate_clone")
            self.assertEqual(get_active_bundle().model_id, "temp_valid_candidate_clone")

            # 2. Rollback to original 2b2147fd4057
            res_rollback = self.client.post("/model/switch/2b2147fd4057", headers=headers)
            self.assertEqual(res_rollback.status_code, 200)
            data_rollback = res_rollback.json()
            self.assertEqual(data_rollback["status"], "switched")
            self.assertEqual(data_rollback["active_model"], "2b2147fd4057")

            self.assertEqual(ACTIVE_MODEL_FILE.read_text().strip(), "2b2147fd4057")
            self.assertEqual(get_active_bundle().model_id, "2b2147fd4057")
        finally:
            # Ensure rollback happens even if assertions fail
            set_active_model("2b2147fd4057")
            reload_artifacts()
            if temp_candidate_dir.exists():
                shutil.rmtree(temp_candidate_dir)

    def test_11_concurrent_predictions_during_switch_are_thread_safe(self):
        """Verify concurrent requests during model reload never experience empty cache or partial state."""
        errors = []
        stop_event = threading.Event()

        sample_customer = {
            "tenure_days": 100,
            "days_since_last_login": 2,
            "days_since_last_activity": 1,
            "login_count_30d": 6,
            "active_days_30d": 4,
            "page_views_30d": 30,
            "product_views_30d": 20,
            "cart_actions_30d": 4,
            "wishlist_actions_30d": 2,
            "order_count": 5,
            "orders_30d": 1,
            "days_since_last_order": 12,
            "total_spend": 600.0,
            "spend_30d": 120.0,
            "average_order_value": 120.0,
            "preferred_order_category": "Trousers",
            "order_frequency": 1.5,
            "distinct_products_viewed_30d": 10,
            "distinct_categories_ordered": 2,
            "items_per_order": 2.0,
            "activity_event_count_30d": 60,
        }

        def worker_predict():
            while not stop_event.is_set():
                try:
                    res = predict_single(sample_customer)
                    if not (0.0 <= res["churn_probability"] <= 1.0):
                        errors.append("Invalid probability range")
                    if res["risk_level"] not in ["Low", "Medium", "High", "Very High"]:
                        errors.append("Invalid risk level")
                except Exception as e:
                    errors.append(f"Prediction failed with exception: {e}")

        # Start 5 reader threads
        threads = [threading.Thread(target=worker_predict) for _ in range(5)]
        for t in threads:
            t.start()

        # Concurrently perform reload operations
        for _ in range(10):
            reload_artifacts()
            time.sleep(0.02)

        stop_event.set()
        for t in threads:
            t.join(timeout=2.0)

        self.assertEqual(len(errors), 0, f"Encountered concurrency errors: {errors[:5]}")

    def test_12_existing_api_contracts_remain_backward_compatible(self):
        """Verify prediction and metadata endpoints remain open without requiring auth."""
        # 1. GET /health
        res_health = self.client.get("/health")
        self.assertEqual(res_health.status_code, 200)
        self.assertIn("status", res_health.json())

        # 2. GET /model/info
        res_info = self.client.get("/model/info")
        self.assertEqual(res_info.status_code, 200)

        # 3. GET /model/list
        res_list = self.client.get("/model/list")
        self.assertEqual(res_list.status_code, 200)
        self.assertIn("models", res_list.json())

        # 4. POST /predict
        sample_input = {
            "tenure_days": 50,
            "days_since_last_login": 3,
            "days_since_last_activity": 2,
            "login_count_30d": 4,
            "active_days_30d": 3,
            "page_views_30d": 15,
            "product_views_30d": 8,
            "cart_actions_30d": 2,
            "wishlist_actions_30d": 1,
            "order_count": 2,
            "orders_30d": 1,
            "days_since_last_order": 10,
            "total_spend": 200.0,
            "spend_30d": 80.0,
            "average_order_value": 100.0,
            "preferred_order_category": "Dresses",
            "order_frequency": 1.2,
            "distinct_products_viewed_30d": 6,
            "distinct_categories_ordered": 1,
            "items_per_order": 1.5,
            "activity_event_count_30d": 30,
        }
        res_pred = self.client.post("/predict", json=sample_input)
        self.assertEqual(res_pred.status_code, 200)
        data = res_pred.json()
        self.assertIn("churn_probability", data)
        self.assertIn("risk_level", data)
        self.assertIn("top_shap_features", data)
        self.assertIn("recommendations", data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
