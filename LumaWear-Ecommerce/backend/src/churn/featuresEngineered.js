/**
 * backend/src/churn/featuresEngineered.js
 *
 * Isolated point-in-time feature engineering module for LumaWear-ChurnIQ Phase 2.
 * Mirrors the Python implementation in ChurnProject/utils/feature_engineering.py with
 * 100% mathematical, unit, and null-handling parity.
 *
 * Features:
 * 1. recency_spread
 * 2. order_inactivity_ratio
 * 3. recent_spend_share
 * 4. recent_order_share
 * 5. activity_density
 * 6. cart_conversion_rate
 * 7. browse_breadth_rate
 * 8. is_dormant_30d
 */

import { churnFeatureNames, extractCustomerFeatures } from "./features.js";

export const ENGINEERED_FEATURE_NAMES = [
  "recency_spread",
  "order_inactivity_ratio",
  "recent_spend_share",
  "recent_order_share",
  "activity_density",
  "cart_conversion_rate",
  "browse_breadth_rate",
  "is_dormant_30d",
];

export const ALL_FEATURE_NAMES_V2 = [
  ...churnFeatureNames,
  ...ENGINEERED_FEATURE_NAMES,
];

function roundFloat(value, decimals = 6) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return null;
  }
  return Number(Number(value).toFixed(decimals));
}

function safeNum(val, defaultVal = 0.0) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) {
    return defaultVal;
  }
  return Number(val);
}

function safeNullableNum(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) {
    return null;
  }
  return Number(val);
}

/**
 * Computes 8 engineered features given a raw feature dictionary.
 * Strictly guarantees division-by-zero protection, finite values, and consistent units.
 *
 * @param {Object} rawFeatures - Dict of raw customer features
 * @returns {Object} Dict of 8 engineered features
 */
export function computeEngineeredFeatures(rawFeatures = {}) {
  const daysOrder = safeNullableNum(rawFeatures.days_since_last_order);
  const daysLogin = safeNullableNum(rawFeatures.days_since_last_login);
  const tenure = safeNullableNum(rawFeatures.tenure_days);

  const orderCnt = safeNum(rawFeatures.order_count, 0.0);
  const orders30 = safeNum(rawFeatures.orders_30d, 0.0);
  const totSpend = safeNum(rawFeatures.total_spend, 0.0);
  const sp30 = safeNum(rawFeatures.spend_30d, 0.0);
  const events30 = safeNum(rawFeatures.activity_event_count_30d, 0.0);
  const actDays = safeNum(rawFeatures.active_days_30d, 0.0);
  const cartAct = safeNum(rawFeatures.cart_actions_30d, 0.0);
  const prodViews = safeNum(rawFeatures.product_views_30d, 0.0);
  const distProd = safeNum(rawFeatures.distinct_products_viewed_30d, 0.0);

  // 1. recency_spread
  let recencySpread = null;
  if (daysOrder !== null && daysLogin !== null) {
    recencySpread = Number(daysOrder - daysLogin);
  }

  // 2. order_inactivity_ratio
  let orderInactivityRatio = null;
  if (daysOrder !== null && tenure !== null) {
    const denom = Number(tenure + 1.0);
    orderInactivityRatio = denom > 0 ? roundFloat(daysOrder / denom, 6) : 0.0;
  }

  // 3. recent_spend_share
  const denomSpend = Number(totSpend + 1.0);
  const recentSpendShare = denomSpend > 0 ? roundFloat(sp30 / denomSpend, 6) : 0.0;

  // 4. recent_order_share
  const denomOrders = Number(orderCnt + 1.0);
  const recentOrderShare = denomOrders > 0 ? roundFloat(orders30 / denomOrders, 6) : 0.0;

  // 5. activity_density
  const denomAct = Number(actDays + 1.0);
  const activityDensity = denomAct > 0 ? roundFloat(events30 / denomAct, 6) : 0.0;

  // 6. cart_conversion_rate
  const denomCart = Number(cartAct + 1.0);
  const cartConversionRate = denomCart > 0 ? roundFloat(orders30 / denomCart, 6) : 0.0;

  // 7. browse_breadth_rate
  const denomBrowse = Number(prodViews + 1.0);
  const browseBreadthRate = denomBrowse > 0 ? roundFloat(distProd / denomBrowse, 6) : 0.0;

  // 8. is_dormant_30d
  const isDormant30d = events30 === 0.0 && orders30 === 0.0 ? 1.0 : 0.0;

  return {
    recency_spread: recencySpread,
    order_inactivity_ratio: orderInactivityRatio,
    recent_spend_share: recentSpendShare,
    recent_order_share: recentOrderShare,
    activity_density: activityDensity,
    cart_conversion_rate: cartConversionRate,
    browse_breadth_rate: browseBreadthRate,
    is_dormant_30d: isDormant30d,
  };
}

/**
 * Isolated end-to-end extraction function that returns raw 21 features plus the
 * 8 engineered features for a single customer.
 * Preserves point-in-time correctness by delegating raw calculation to extractCustomerFeatures.
 */
export function extractCustomerFeaturesV2({ user, activities = [], orders = [], asOfDate }) {
  const raw = extractCustomerFeatures({ user, activities, orders, asOfDate });
  const engineered = computeEngineeredFeatures(raw);

  return {
    ...raw,
    ...engineered,
  };
}
