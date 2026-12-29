"""
utils/tree_shap_adapter.py

Unified TreeSHAP explanation adapter for tree ensemble models.
Standardizes SHAP outputs across XGBoost, Extra Trees, and Random Forest:
- Extracts positive-class (churn = 1) feature contributions into a consistent 2D array (N, n_features) or 1D vector (n_features,) for a single row.
- Preserves exact feature alignment and column order.
- Guarantees SHAP additive property:
    base_value + sum(shap_values) == model_output
    (in probability space for RF/ET, or margin/log-odds space for XGBoost).
- Prevents 3D tensor shape mismatches and TypeError in downstream serializers.
"""

from typing import Union, List, Optional
import numpy as np
import shap


class TreeExplainerAdapter:
    """
    Candidate explanation adapter wrapping shap.TreeExplainer.
    Standardizes output format so downstream consumers receive a 1D vector
    of length `n_features` per row, strictly representing the positive-class
    (churn = 1) attribution.
    """

    def __init__(self, model, feature_names: Optional[List[str]] = None, data: Optional[np.ndarray] = None):
        self.model = model
        self.feature_names = feature_names
        if data is not None:
            self.explainer = shap.TreeExplainer(model, data=data)
        else:
            self.explainer = shap.TreeExplainer(model)

        # Determine positive class index (churn = 1)
        if hasattr(model, "classes_"):
            classes_list = list(model.classes_)
            self.pos_idx = classes_list.index(1) if 1 in classes_list else len(classes_list) - 1
        else:
            self.pos_idx = 1

        # Extract base value / expected value for the positive class
        exp_val = self.explainer.expected_value
        if isinstance(exp_val, (list, np.ndarray)) and len(exp_val) > 1:
            self.expected_value = float(exp_val[self.pos_idx])
            self.output_space = "probability"
        elif isinstance(exp_val, (list, np.ndarray)) and len(exp_val) == 1:
            self.expected_value = float(exp_val[0])
            self.output_space = "margin"
        else:
            self.expected_value = float(exp_val)
            self.output_space = "margin" if "XGB" in type(model).__name__ else "probability"

    def shap_values(self, X: Union[np.ndarray, List]) -> np.ndarray:
        """
        Compute SHAP values for X and return strictly the positive-class attributions.

        Args:
            X: 2D array-like of shape (N, n_features)

        Returns:
            np.ndarray:
              - If N == 1, 2D array of shape (1, n_features) so that shap_values[0] is (n_features,)
              - If N > 1, 2D array of shape (N, n_features)
        """
        raw = self.explainer.shap_values(X)

        if isinstance(raw, np.ndarray):
            if raw.ndim == 3:
                # Shape (N, n_features, n_classes) -> extract positive class
                return raw[:, :, self.pos_idx]
            elif raw.ndim == 2:
                # Shape (N, n_features) -> already 2D (e.g. XGBoost)
                return raw
            elif raw.ndim == 1:
                return raw.reshape(1, -1)
            else:
                raise ValueError(f"Unexpected SHAP array ndim: {raw.ndim}")
        elif isinstance(raw, list):
            # List of arrays per class -> extract positive class array
            return raw[self.pos_idx]
        else:
            raise TypeError(f"Unexpected SHAP output type: {type(raw)}")

    def explain_row(self, x_row: np.ndarray, top_n: int = 5) -> List[dict]:
        """
        Generate structured SHAP feature attributions for a single row.
        """
        if x_row.ndim == 1:
            x_2d = x_row.reshape(1, -1)
        else:
            x_2d = x_row

        vals = self.shap_values(x_2d)[0]
        top_indices = np.argsort(np.abs(vals))[::-1][:top_n]

        explanations = []
        for idx in top_indices:
            name = self.feature_names[idx] if self.feature_names and idx < len(self.feature_names) else f"feature_{idx}"
            sval = float(vals[idx])
            explanations.append({
                "feature": name,
                "shap_value": round(sval, 4),
                "direction": "increases_churn" if sval > 0 else "reduces_churn",
            })
        return explanations
