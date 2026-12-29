import sys
sys.path.insert(0, ".")
import json
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

from backend.main import app
from utils.config import ACTIVE_MODEL_FILE, get_active_model_dir, ARTIFACTS_BASE

client = TestClient(app)

SAMPLE_CUSTOMER = {
    "user_id": "u-test-01",
    "tenure_days": 120.0,
    "days_since_last_login": 1.0,
    "days_since_last_activity": 1.0,
    "login_count_30d": 12.0,
    "active_days_30d": 8.0,
    "page_views_30d": 45.0,
    "product_views_30d": 20.0,
    "cart_actions_30d": 5.0,
    "wishlist_actions_30d": 2.0,
    "order_count": 4.0,
    "orders_30d": 2.0,
    "days_since_last_order": 10.0,
    "total_spend": 540.0,
    "spend_30d": 180.0,
    "average_order_value": 135.0,
    "preferred_order_category": "Apparel",
    "order_frequency": 1.0,
    "distinct_products_viewed_30d": 10.0,
    "distinct_categories_ordered": 2.0,
    "items_per_order": 2.5,
    "activity_event_count_30d": 65.0,
}

print("=== VERIFYING MODEL SWITCHING, PREDICTION, AND ROLLBACK ===")

initial_active = ACTIVE_MODEL_FILE.read_text().strip()
print(f"Initial active model: {initial_active}")
assert initial_active == "2b2147fd4057"

try:
    # 1. Test model list endpoint
    res = client.get("/model/list")
    assert res.status_code == 200
    models = [m["id"] for m in res.json()["models"]]
    print(f"Available models in /model/list: {models}")
    assert "candidate_xgb_tuned" in models
    assert "2b2147fd4057" in models

    # 2. Test switching to candidate model
    print("\n1. Switching to candidate_xgb_tuned via POST /model/switch...")
    res = client.post("/model/switch/candidate_xgb_tuned")
    assert res.status_code == 200
    assert res.json()["active_model"] == "candidate_xgb_tuned"
    print("   [OK] Model successfully switched to candidate_xgb_tuned.")

    # 3. Test /health and /model/info
    res_health = client.get("/health")
    assert res_health.status_code == 200
    assert res_health.json()["status"] == "ok"

    res_info = client.get("/model/info")
    assert res_info.status_code == 200
    info = res_info.json()
    assert info["model_version"] == "3.0.0-candidate-groupcv"
    assert info["auc_cv"] >= 0.80
    assert info["n_features_raw"] == 21
    assert info["n_features_post_ohe"] == 29
    print(f"   [OK] /model/info returns version: {info['model_version']}, Group CV AUC: {info['auc_cv']}")

    # 4. Test /predict single customer
    print("\n2. Testing POST /predict...")
    res_pred = client.post("/predict", json=SAMPLE_CUSTOMER)
    assert res_pred.status_code == 200
    data = res_pred.json()
    assert "churn_probability" in data
    assert "churn_percentage" in data
    assert data["risk_level"] in ["Low", "Medium", "High", "Very High"]
    assert len(data["top_shap_features"]) == 5
    assert len(data["recommendations"]) == 3
    print(f"   [OK] /predict: P={data['churn_probability']}, Tier={data['risk_level']}, SHAP features={len(data['top_shap_features'])}, Recs={len(data['recommendations'])}")

    # 5. Test POST /predict/batch
    print("\n3. Testing POST /predict/batch...")
    batch_payload = {"customers": [SAMPLE_CUSTOMER, SAMPLE_CUSTOMER]}
    res_batch = client.post("/predict/batch", json=batch_payload)
    assert res_batch.status_code == 200
    batch_data = res_batch.json()
    assert batch_data["total"] == 2
    assert len(batch_data["predictions"]) == 2
    print(f"   [OK] /predict/batch: Scored {batch_data['total']} customers successfully.")

    # 6. Test GET /features/importance
    res_fi = client.get("/features/importance")
    assert res_fi.status_code == 200
    fi = res_fi.json()["feature_importance"]
    assert len(fi) == 29
    top_feat = list(fi.keys())[0]
    print(f"   [OK] /features/importance: 29 features returned. Top feature: {top_feat} ({fi[top_feat]:.4f})")

finally:
    # 7. Safe Rollback to 2b2147fd4057
    print("\n4. Executing safe rollback to production active model 2b2147fd4057...")
    res_rollback = client.post("/model/switch/2b2147fd4057")
    assert res_rollback.status_code == 200
    assert res_rollback.json()["active_model"] == "2b2147fd4057"

    restored_active = ACTIVE_MODEL_FILE.read_text().strip()
    assert restored_active == "2b2147fd4057"
    print(f"   [OK] Rollback complete. Active model verified: {restored_active}")

print("\n" + "=" * 65)
print(" ALL DEPLOYMENT-READINESS INTEGRATION CHECKS PASSED PERFECTLY!")
print("=" * 65)
