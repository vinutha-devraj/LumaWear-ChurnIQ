"""
utils/feature_engineering.py

Shared point-in-time feature engineering logic for LumaWear-ChurnIQ Phase 2.
Implements the 8 verified behavioral ratio and interaction features:
1. recency_spread
2. order_inactivity_ratio
3. recent_spend_share
4. recent_order_share
5. activity_density
6. cart_conversion_rate
7. browse_breadth_rate
8. is_dormant_30d

Supports both pandas DataFrame (for vectorized batch training) and dict
(for single-customer live inference).
Guarantees point-in-time correctness and mathematical safety (no division-by-zero, no infinite values).
"""

from typing import Union, Dict, Any, List
import numpy as np
import pandas as pd

RAW_NUM_COLS = [
    "tenure_days", "days_since_last_login", "days_since_last_activity",
    "login_count_30d", "active_days_30d", "page_views_30d", "product_views_30d",
    "cart_actions_30d", "wishlist_actions_30d", "order_count", "orders_30d",
    "days_since_last_order", "total_spend", "spend_30d", "average_order_value",
    "order_frequency", "distinct_products_viewed_30d", "distinct_categories_ordered",
    "items_per_order", "activity_event_count_30d"
]

CAT_COLS = ["preferred_order_category"]

RAW_FEATURES = RAW_NUM_COLS + CAT_COLS

ENGINEERED_FEATURE_NAMES = [
    "recency_spread",
    "order_inactivity_ratio",
    "recent_spend_share",
    "recent_order_share",
    "activity_density",
    "cart_conversion_rate",
    "browse_breadth_rate",
    "is_dormant_30d"
]

ALL_NUM_COLS_V2 = RAW_NUM_COLS + ENGINEERED_FEATURE_NAMES
ALL_FEATURES_V2 = ALL_NUM_COLS_V2 + CAT_COLS


def compute_engineered_features_dict(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Compute 8 engineered features for a single customer record dictionary.
    Safely handles missing values, None, and zero denominators.
    """
    # Safe numerical extraction
    def _val(k, default=0.0):
        v = record.get(k)
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return default
        return float(v)

    def _nullable_val(k):
        v = record.get(k)
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return None
        return float(v)

    days_order = _nullable_val("days_since_last_order")
    days_login = _nullable_val("days_since_last_login")
    tenure = _nullable_val("tenure_days")

    order_cnt = _val("order_count", 0.0)
    orders_30 = _val("orders_30d", 0.0)
    tot_spend = _val("total_spend", 0.0)
    sp_30 = _val("spend_30d", 0.0)
    events_30 = _val("activity_event_count_30d", 0.0)
    act_days = _val("active_days_30d", 0.0)
    cart_act = _val("cart_actions_30d", 0.0)
    prod_views = _val("product_views_30d", 0.0)
    dist_prod = _val("distinct_products_viewed_30d", 0.0)

    # 1. recency_spread
    if days_order is not None and days_login is not None:
        recency_spread = float(days_order - days_login)
    else:
        recency_spread = None

    # 2. order_inactivity_ratio
    if days_order is not None and tenure is not None:
        denom = float(tenure + 1.0)
        order_inactivity_ratio = round(float(days_order / denom), 6) if denom > 0 else 0.0
    else:
        order_inactivity_ratio = None

    # 3. recent_spend_share
    denom_spend = float(tot_spend + 1.0)
    recent_spend_share = round(float(sp_30 / denom_spend), 6) if denom_spend > 0 else 0.0

    # 4. recent_order_share
    denom_orders = float(order_cnt + 1.0)
    recent_order_share = round(float(orders_30 / denom_orders), 6) if denom_orders > 0 else 0.0

    # 5. activity_density
    denom_act = float(act_days + 1.0)
    activity_density = round(float(events_30 / denom_act), 6) if denom_act > 0 else 0.0

    # 6. cart_conversion_rate
    denom_cart = float(cart_act + 1.0)
    cart_conversion_rate = round(float(orders_30 / denom_cart), 6) if denom_cart > 0 else 0.0

    # 7. browse_breadth_rate
    denom_browse = float(prod_views + 1.0)
    browse_breadth_rate = round(float(dist_prod / denom_browse), 6) if denom_browse > 0 else 0.0

    # 8. is_dormant_30d
    is_dormant_30d = 1.0 if (events_30 == 0.0 and orders_30 == 0.0) else 0.0

    return {
        "recency_spread": recency_spread,
        "order_inactivity_ratio": order_inactivity_ratio,
        "recent_spend_share": recent_spend_share,
        "recent_order_share": recent_order_share,
        "activity_density": activity_density,
        "cart_conversion_rate": cart_conversion_rate,
        "browse_breadth_rate": browse_breadth_rate,
        "is_dormant_30d": is_dormant_30d,
    }


def compute_engineered_features_df(df_in: pd.DataFrame) -> pd.DataFrame:
    """
    Vectorized computation of 8 engineered features for pandas DataFrame.
    """
    d = df_in.copy()
    d["recency_spread"] = d["days_since_last_order"] - d["days_since_last_login"]
    d["order_inactivity_ratio"] = (d["days_since_last_order"] / (d["tenure_days"] + 1.0)).round(6)
    d["recent_spend_share"] = (d["spend_30d"] / (d["total_spend"] + 1.0)).round(6)
    d["recent_order_share"] = (d["orders_30d"] / (d["order_count"] + 1.0)).round(6)
    d["activity_density"] = (d["activity_event_count_30d"] / (d["active_days_30d"] + 1.0)).round(6)
    d["cart_conversion_rate"] = (d["orders_30d"] / (d["cart_actions_30d"] + 1.0)).round(6)
    d["browse_breadth_rate"] = (d["distinct_products_viewed_30d"] / (d["product_views_30d"] + 1.0)).round(6)
    d["is_dormant_30d"] = ((d["activity_event_count_30d"] == 0) & (d["orders_30d"] == 0)).astype(float)
    return d


def compute_engineered_features(data: Union[pd.DataFrame, Dict[str, Any]]) -> Union[pd.DataFrame, Dict[str, Any]]:
    """
    Universal entry point: computes engineered features for either DataFrame or dict.
    """
    if isinstance(data, pd.DataFrame):
        return compute_engineered_features_df(data)
    elif isinstance(data, dict):
        fe = compute_engineered_features_dict(data)
        out = dict(data)
        out.update(fe)
        return out
    else:
        raise TypeError(f"Expected DataFrame or dict, got {type(data)}")
