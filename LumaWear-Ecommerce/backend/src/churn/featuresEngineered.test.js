/**
 * backend/src/churn/featuresEngineered.test.js
 *
 * Unit tests for isolated Phase 2 feature engineering module.
 * Verifies mathematical safety, division-by-zero protection, point-in-time correctness,
 * and parity across diverse customer personas.
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
  ENGINEERED_FEATURE_NAMES,
  ALL_FEATURE_NAMES_V2,
  computeEngineeredFeatures,
  extractCustomerFeaturesV2,
} from "./featuresEngineered.js";

test("ENGINEERED_FEATURE_NAMES has exactly 8 features", () => {
  assert.equal(ENGINEERED_FEATURE_NAMES.length, 8);
  assert.deepEqual(ENGINEERED_FEATURE_NAMES, [
    "recency_spread",
    "order_inactivity_ratio",
    "recent_spend_share",
    "recent_order_share",
    "activity_density",
    "cart_conversion_rate",
    "browse_breadth_rate",
    "is_dormant_30d",
  ]);
});

test("ALL_FEATURE_NAMES_V2 has 29 features (21 raw + 8 engineered)", () => {
  assert.equal(ALL_FEATURE_NAMES_V2.length, 29);
});

test("Normal existing customer computes exact engineered values", () => {
  const raw = {
    user_id: "user_normal",
    tenure_days: 100,
    days_since_last_login: 5,
    days_since_last_order: 25,
    order_count: 5,
    orders_30d: 1,
    total_spend: 500,
    spend_30d: 100,
    active_days_30d: 10,
    activity_event_count_30d: 50,
    cart_actions_30d: 4,
    product_views_30d: 20,
    distinct_products_viewed_30d: 10,
  };

  const fe = computeEngineeredFeatures(raw);

  // recency_spread = 25 - 5 = 20
  assert.equal(fe.recency_spread, 20);
  // order_inactivity_ratio = 25 / (100 + 1) = 25 / 101 ~ 0.247525
  assert.equal(fe.order_inactivity_ratio, 0.247525);
  // recent_spend_share = 100 / (500 + 1) = 100 / 501 ~ 0.199601
  assert.equal(fe.recent_spend_share, 0.199601);
  // recent_order_share = 1 / (5 + 1) = 1 / 6 ~ 0.166667
  assert.equal(fe.recent_order_share, 0.166667);
  // activity_density = 50 / (10 + 1) = 50 / 11 ~ 4.545455
  assert.equal(fe.activity_density, 4.545455);
  // cart_conversion_rate = 1 / (4 + 1) = 1 / 5 = 0.2
  assert.equal(fe.cart_conversion_rate, 0.2);
  // browse_breadth_rate = 10 / (20 + 1) = 10 / 21 ~ 0.476190
  assert.equal(fe.browse_breadth_rate, 0.47619);
  // is_dormant_30d = 0.0 (events > 0, orders > 0)
  assert.equal(fe.is_dormant_30d, 0.0);
});

test("Prospective customer with zero orders and null recency", () => {
  const raw = {
    user_id: "user_prospective",
    tenure_days: 10,
    days_since_last_login: 2,
    days_since_last_order: null,
    order_count: 0,
    orders_30d: 0,
    total_spend: 0,
    spend_30d: 0,
    active_days_30d: 3,
    activity_event_count_30d: 15,
    cart_actions_30d: 2,
    product_views_30d: 8,
    distinct_products_viewed_30d: 4,
  };

  const fe = computeEngineeredFeatures(raw);

  // recency_spread and order_inactivity_ratio should be null (not NaN)
  assert.equal(fe.recency_spread, null);
  assert.equal(fe.order_inactivity_ratio, null);
  // spend and order shares should be 0.0 (not NaN)
  assert.equal(fe.recent_spend_share, 0.0);
  assert.equal(fe.recent_order_share, 0.0);
  // activity_density = 15 / (3 + 1) = 3.75
  assert.equal(fe.activity_density, 3.75);
  // cart_conversion_rate = 0 / (2 + 1) = 0.0
  assert.equal(fe.cart_conversion_rate, 0.0);
  // browse_breadth_rate = 4 / (8 + 1) = 4 / 9 ~ 0.444444
  assert.equal(fe.browse_breadth_rate, 0.444444);
  // not dormant because activity_event_count_30d > 0
  assert.equal(fe.is_dormant_30d, 0.0);
});

test("Completely dormant customer flag", () => {
  const raw = {
    user_id: "user_dormant",
    tenure_days: 180,
    days_since_last_login: 65,
    days_since_last_order: 95,
    order_count: 3,
    orders_30d: 0,
    total_spend: 250,
    spend_30d: 0,
    active_days_30d: 0,
    activity_event_count_30d: 0,
    cart_actions_30d: 0,
    product_views_30d: 0,
    distinct_products_viewed_30d: 0,
  };

  const fe = computeEngineeredFeatures(raw);

  assert.equal(fe.is_dormant_30d, 1.0);
  assert.equal(fe.recent_spend_share, 0.0);
  assert.equal(fe.recent_order_share, 0.0);
  assert.equal(fe.activity_density, 0.0);
  assert.equal(fe.cart_conversion_rate, 0.0);
  assert.equal(fe.browse_breadth_rate, 0.0);
  assert.equal(fe.recency_spread, 30);
  assert.equal(fe.order_inactivity_ratio, 0.524862);
});

test("Zero denominators protection across all denominators", () => {
  const extremeZero = {
    tenure_days: 0,
    days_since_last_login: 0,
    days_since_last_order: 0,
    order_count: 0,
    orders_30d: 0,
    total_spend: 0,
    spend_30d: 0,
    active_days_30d: 0,
    activity_event_count_30d: 0,
    cart_actions_30d: 0,
    product_views_30d: 0,
    distinct_products_viewed_30d: 0,
  };

  const fe = computeEngineeredFeatures(extremeZero);

  for (const key of ENGINEERED_FEATURE_NAMES) {
    const val = fe[key];
    assert.notEqual(val, undefined);
    if (val !== null) {
      assert.equal(Number.isFinite(val), true, `Feature ${key} produced non-finite: ${val}`);
      assert.equal(Number.isNaN(val), false, `Feature ${key} produced NaN: ${val}`);
    }
  }
});
