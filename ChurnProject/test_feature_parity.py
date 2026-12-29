"""
test_feature_parity.py

Automated Training-Serving Parity Test Suite between:
- Python training pipeline: ChurnProject/utils/feature_engineering.py
- Node.js serving pipeline: LumaWear-Ecommerce/backend/src/churn/featuresEngineered.js

Tests 8 engineered features across:
1. Normal existing customers
2. Zero-order prospective customers
3. Zero-activity dormant customers
4. Missing optional fields (nulls/undefined)
5. Zero denominators across all division formulas
6. High-volume and extreme boundary values
7. 100 actual dataset records from lumawear_churn_dataset.csv
"""

import sys
import unittest
import json
import subprocess
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, ".")
from utils.feature_engineering import (
    ENGINEERED_FEATURE_NAMES,
    compute_engineered_features_dict,
)

NODE_BACKEND_DIR = Path("../LumaWear-Ecommerce/backend").resolve()

def run_node_feature_calc(records):
    """
    Passes a list of record dictionaries to Node.js via stdin and returns computed engineered features.
    """
    node_script = """
    import fs from 'node:fs';
    import { computeEngineeredFeatures } from './src/churn/featuresEngineered.js';

    const inputData = fs.readFileSync(0, 'utf8');
    const records = JSON.parse(inputData);
    const results = records.map((r) => computeEngineeredFeatures(r));
    process.stdout.write(JSON.stringify(results));
    """
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", node_script],
        input=json.dumps(records),
        cwd=NODE_BACKEND_DIR,
        capture_output=True,
        text=True
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Node execution failed: {proc.stderr}")
    return json.loads(proc.stdout)


class TestFeatureParity(unittest.TestCase):

    def assert_feature_parity(self, py_dict, js_dict, tolerance=1e-5, case_name=""):
        """
        Verify identical keys, identical nulls, and numeric parity within tolerance.
        """
        for feature in ENGINEERED_FEATURE_NAMES:
            self.assertIn(feature, py_dict, f"[{case_name}] Missing {feature} in Python")
            self.assertIn(feature, js_dict, f"[{case_name}] Missing {feature} in Node.js")

            py_val = py_dict[feature]
            js_val = js_dict[feature]

            # Null / None handling
            if py_val is None or (isinstance(py_val, float) and np.isnan(py_val)):
                self.assertIsNone(js_val, f"[{case_name}] Feature {feature}: Python is None but Node is {js_val}")
            else:
                self.assertIsNotNone(js_val, f"[{case_name}] Feature {feature}: Python is {py_val} but Node is None")
                diff = abs(float(py_val) - float(js_val))
                self.assertLessEqual(
                    diff, tolerance,
                    f"[{case_name}] Feature {feature} divergence: Python={py_val}, Node={js_val}, diff={diff}"
                )

    def test_1_normal_existing_customer(self):
        """Parity on standard multi-order active customer."""
        record = {
            "days_since_last_order": 25,
            "days_since_last_login": 5,
            "tenure_days": 100,
            "spend_30d": 120.50,
            "total_spend": 600.00,
            "orders_30d": 2,
            "order_count": 6,
            "activity_event_count_30d": 45,
            "active_days_30d": 9,
            "cart_actions_30d": 5,
            "product_views_30d": 30,
            "distinct_products_viewed_30d": 15
        }
        py_res = compute_engineered_features_dict(record)
        js_res = run_node_feature_calc([record])[0]
        self.assert_feature_parity(py_res, js_res, case_name="Normal Customer")

    def test_2_zero_order_prospective_customer(self):
        """Parity on prospective customer with zero orders."""
        record = {
            "days_since_last_order": None,
            "days_since_last_login": 3,
            "tenure_days": 14,
            "spend_30d": 0.0,
            "total_spend": 0.0,
            "orders_30d": 0,
            "order_count": 0,
            "activity_event_count_30d": 20,
            "active_days_30d": 4,
            "cart_actions_30d": 3,
            "product_views_30d": 10,
            "distinct_products_viewed_30d": 6
        }
        py_res = compute_engineered_features_dict(record)
        js_res = run_node_feature_calc([record])[0]
        self.assert_feature_parity(py_res, js_res, case_name="Zero-Order Customer")

    def test_3_zero_activity_dormant_customer(self):
        """Parity on completely dormant customer."""
        record = {
            "days_since_last_order": 90,
            "days_since_last_login": 60,
            "tenure_days": 200,
            "spend_30d": 0.0,
            "total_spend": 450.0,
            "orders_30d": 0,
            "order_count": 4,
            "activity_event_count_30d": 0,
            "active_days_30d": 0,
            "cart_actions_30d": 0,
            "product_views_30d": 0,
            "distinct_products_viewed_30d": 0
        }
        py_res = compute_engineered_features_dict(record)
        js_res = run_node_feature_calc([record])[0]
        self.assert_feature_parity(py_res, js_res, case_name="Dormant Customer")
        self.assertEqual(py_res["is_dormant_30d"], 1.0)
        self.assertEqual(js_res["is_dormant_30d"], 1.0)

    def test_4_missing_optional_fields(self):
        """Parity on sparse records with missing fields."""
        record = {
            "days_since_last_login": None,
            "days_since_last_order": None,
            "tenure_days": None,
        }
        py_res = compute_engineered_features_dict(record)
        js_res = run_node_feature_calc([record])[0]
        self.assert_feature_parity(py_res, js_res, case_name="Missing Optional Fields")

    def test_5_zero_denominators(self):
        """Parity on all denominators set to zero simultaneously."""
        record = {
            "tenure_days": 0,
            "days_since_last_login": 0,
            "days_since_last_order": 0,
            "order_count": 0,
            "orders_30d": 0,
            "total_spend": 0,
            "spend_30d": 0,
            "active_days_30d": 0,
            "activity_event_count_30d": 0,
            "cart_actions_30d": 0,
            "product_views_30d": 0,
            "distinct_products_viewed_30d": 0
        }
        py_res = compute_engineered_features_dict(record)
        js_res = run_node_feature_calc([record])[0]
        self.assert_feature_parity(py_res, js_res, case_name="Zero Denominators")

    def test_6_high_volume_and_extreme_values(self):
        """Parity on high volume power buyers."""
        record = {
            "days_since_last_order": 1,
            "days_since_last_login": 0,
            "tenure_days": 730,
            "spend_30d": 4500.0,
            "total_spend": 28500.0,
            "orders_30d": 12,
            "order_count": 95,
            "activity_event_count_30d": 1250,
            "active_days_30d": 28,
            "cart_actions_30d": 45,
            "product_views_30d": 350,
            "distinct_products_viewed_30d": 180
        }
        py_res = compute_engineered_features_dict(record)
        js_res = run_node_feature_calc([record])[0]
        self.assert_feature_parity(py_res, js_res, case_name="High-Volume Power Buyer")

    def test_7_historical_dataset_sample_batch_parity(self):
        """Parity across 100 randomly sampled rows from lumawear_churn_dataset.csv."""
        df = pd.read_csv("data/lumawear_churn_dataset.csv")
        sample_df = df.sample(n=100, random_state=42)
        records = sample_df.to_dict(orient="records")

        py_results = [compute_engineered_features_dict(r) for r in records]
        js_results = run_node_feature_calc(records)

        self.assertEqual(len(py_results), 100)
        self.assertEqual(len(js_results), 100)

        for i in range(100):
            self.assert_feature_parity(
                py_results[i], js_results[i],
                case_name=f"Dataset Sample Row {i}"
            )


if __name__ == "__main__":
    unittest.main()
