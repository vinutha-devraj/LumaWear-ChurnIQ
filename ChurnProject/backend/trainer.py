"""
backend/trainer.py

Tier 2: Dynamic pipeline builder and trainer.
Takes any dataframe + inferred schema, builds a sklearn pipeline,
trains XGBoost, computes SHAP, and saves all artifacts.
Works identically to the original notebook but fully automated.
"""

import json
import time
import warnings
import numpy as np
import pandas as pd
import joblib
import shap

from pathlib import Path
from typing import Optional

from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.model_selection import StratifiedKFold, StratifiedGroupKFold, cross_val_score
from sklearn.metrics import (
    roc_auc_score, average_precision_score, accuracy_score,
    precision_score, recall_score, f1_score, confusion_matrix,
    roc_curve, precision_recall_curve
)

from xgboost import XGBClassifier

warnings.filterwarnings("ignore")


# ─── Main Training Function ────────────────────────────────────────────────────

def train_model(
    df: pd.DataFrame,
    schema: dict,
    artifacts_dir: Path,
    progress_callback=None,
    model_config: Optional[dict] = None,
    fit_scope: str = "dev",
    model_version: str = "3.0.0-groupcv-regularized",
    classification_threshold: Optional[float] = None,
) -> dict:
    """
    Full training pipeline for any dataset with group-aware CV and leak-free artifact serialization.

    Args:
        df:                Raw uploaded dataframe
        schema:            Inferred schema from schema_inferrer.infer_schema()
        artifacts_dir:     Where to save all artifacts (e.g. artifacts/candidate_xgb_tuned/)
        progress_callback: Optional callable(step: str, pct: int) for progress updates
        model_config:      Optional custom hyperparameter dict for the classifier
        fit_scope:         "dev" (strictly fitted on development cohort, zero test leakage) or "full"
        model_version:     Semantic model version string
        classification_threshold: Optional explicit decision threshold. When omitted,
            selects the threshold maximizing F1 on development-only group OOF predictions.

    Returns:
        result dict with complete training, CV, test, and threshold metrics
    """

    def _progress(step: str, pct: int):
        if progress_callback:
            progress_callback(step, pct)

    start_time = time.time()
    if fit_scope not in {"dev", "full"}:
        raise ValueError("fit_scope must be either 'dev' or 'full'.")
    artifacts_dir = Path(artifacts_dir)
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    result = {
        "auc_cv":             None,
        "auc_cv_std":         None,
        "auc_cv_row":         None,
        "auc_cv_row_std":     None,
        "auc_cv_group":       None,
        "auc_cv_group_std":   None,
        "auc_train":          None,
        "auc_test":           None,
        "pr_auc_test":        None,
        "accuracy_test":      None,
        "precision_test":     None,
        "recall_test":        None,
        "f1_test":            None,
        "confusion_matrix_test": None,
        "overfit_gap":        None,
        "feature_importance": {},
        "feature_order":      [],
        "warnings":           schema.get("warnings", []),
        "duration_seconds":   None,
        "n_features":         0,
        "dataset_hash":       schema.get("dataset_hash", "unknown"),
        "dataset_name":       schema.get("dataset_name", "unknown"),
        "n_rows":             len(df),
        "churn_rate":         schema.get("churn_rate", None),
        "fit_scope":          fit_scope,
        "model_version":      model_version,
        "classification_threshold": classification_threshold,
        "evaluation":         {},
    }

    # ── Step 1: Prepare data ──────────────────────────────────────────────────
    _progress("Preparing data", 5)

    target_col    = schema["target_col"]
    numeric_cols  = schema["numeric_cols"]
    cat_cols      = schema["categorical_cols"]
    drop_cols     = schema["drop_cols"]

    # Check for grouping column (e.g. user_id in panel datasets)
    group_col = None
    for id_c in schema.get("id_cols", []):
        if id_c in df.columns:
            group_col = id_c
            break

    groups = df[group_col] if group_col and df[group_col].nunique() < len(df) else None

    # Separate features and target
    from utils.schema_inferrer import normalise_target
    y_raw = df[target_col]
    y = normalise_target(y_raw)

    if y is None:
        raise ValueError(
            f"Could not convert target column '{target_col}' to binary 0/1. "
            f"Unique values: {y_raw.unique().tolist()}"
        )

    # Keep only feature columns that exist in the dataframe
    numeric_cols = [c for c in numeric_cols if c in df.columns]
    cat_cols     = [c for c in cat_cols     if c in df.columns]

    X = df[numeric_cols + cat_cols].copy()
    result["n_features"] = len(numeric_cols) + len(cat_cols)

    # ── Step 2: Build preprocessing pipeline ─────────────────────────────────
    _progress("Building pipeline", 15)

    numeric_transformer = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler",  StandardScaler())
    ])

    categorical_transformer = Pipeline([
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("ohe",     OneHotEncoder(handle_unknown="ignore", sparse_output=False))
    ])

    preprocessor = ColumnTransformer(
        transformers=[
            ("num", numeric_transformer, numeric_cols),
            ("cat", categorical_transformer, cat_cols),
        ],
        remainder="drop"
    )

    # ── Step 3: Disjoint customer holdout for diagnostic evaluation ────────────
    _progress("Splitting train and held-out test sets", 20)

    # If grouping key exists (e.g. user_id panel data), split by customer to prevent leakage
    if groups is not None:
        outer_splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
        dev_idx, test_idx = next(outer_splitter.split(X, y, groups))
    else:
        outer_splitter = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
        dev_idx, test_idx = next(outer_splitter.split(X, y))

    X_dev, y_dev = X.iloc[dev_idx].copy(), y.iloc[dev_idx].copy()
    X_test, y_test = X.iloc[test_idx].copy(), y.iloc[test_idx].copy()
    groups_dev = groups.iloc[dev_idx] if groups is not None else None

    churn_rate_dev = float(y_dev.mean())
    class_weight   = _get_scale_pos_weight(churn_rate_dev)

    # ── Step 4: Configure Classifier ─────────────────────────────────────────
    _progress("Configuring regularized classifier", 25)

    default_xgb_params = {
        "n_estimators":     220,
        "max_depth":        3,
        "learning_rate":    0.04,
        "subsample":        0.85,
        "colsample_bytree": 0.75,
        "scale_pos_weight": 1.8,
        "reg_alpha":        1.5,
        "reg_lambda":       5.0,
        "min_child_weight": 6,
        "use_label_encoder": False,
        "eval_metric":      "logloss",
        "random_state":     42,
        "n_jobs":           -1,
    }

    xgb_params = model_config if model_config is not None else default_xgb_params

    dev_pipeline = Pipeline([
        ("preprocessor", preprocessor),
        ("model",        XGBClassifier(**xgb_params))
    ])

    # ── Step 5: Group-Aware Cross-Validation on Development Set Only ───────────
    _progress("Running group-aware cross-validation on development cohort", 30)

    # Row-level CV for comparison and transparency
    skf_cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_scores_row = cross_val_score(
        dev_pipeline, X_dev, y_dev,
        cv=skf_cv,
        scoring="roc_auc",
        n_jobs=-1
    )
    result["auc_cv_row"]     = round(float(cv_scores_row.mean()), 4)
    result["auc_cv_row_std"] = round(float(cv_scores_row.std()), 4)

    # Primary Group-Level CV if customer groups are present
    oof_dev_probas = np.zeros(len(y_dev))
    if groups_dev is not None:
        sgkf_cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
        cv_scores_group = cross_val_score(
            dev_pipeline, X_dev, y_dev,
            cv=sgkf_cv,
            groups=groups_dev,
            scoring="roc_auc",
            n_jobs=-1
        )
        result["auc_cv_group"]     = round(float(cv_scores_group.mean()), 4)
        result["auc_cv_group_std"] = round(float(cv_scores_group.std()), 4)
        result["auc_cv"]           = result["auc_cv_group"]
        result["auc_cv_std"]       = result["auc_cv_group_std"]

        # Collect out-of-fold validation probabilities for threshold optimization
        for tr_i, val_i in sgkf_cv.split(X_dev, y_dev, groups_dev):
            fold_pipe = Pipeline([
                ("preprocessor", preprocessor),
                ("model", XGBClassifier(**xgb_params))
            ])
            fold_pipe.fit(X_dev.iloc[tr_i], y_dev.iloc[tr_i])
            oof_dev_probas[val_i] = fold_pipe.predict_proba(X_dev.iloc[val_i])[:, 1]
    else:
        result["auc_cv"]     = result["auc_cv_row"]
        result["auc_cv_std"] = result["auc_cv_row_std"]
        for tr_i, val_i in skf_cv.split(X_dev, y_dev):
            fold_pipe = Pipeline([
                ("preprocessor", preprocessor),
                ("model", XGBClassifier(**xgb_params))
            ])
            fold_pipe.fit(X_dev.iloc[tr_i], y_dev.iloc[tr_i])
            oof_dev_probas[val_i] = fold_pipe.predict_proba(X_dev.iloc[val_i])[:, 1]

    # Evaluate validation threshold curve
    threshold_curve = []
    best_f1_thresh = 0.50
    best_f1_score = 0.0
    for th in np.arange(0.10, 0.91, 0.01):
        th_preds = (oof_dev_probas >= th).astype(int)
        th_f1 = float(f1_score(y_dev, th_preds))
        th_cm = confusion_matrix(y_dev, th_preds)
        if th_f1 > best_f1_score:
            best_f1_score = th_f1
            best_f1_thresh = th
        threshold_curve.append({
            "threshold": th,
            "accuracy": round(float(accuracy_score(y_dev, th_preds)), 4),
            "precision": round(float(precision_score(y_dev, th_preds)), 4),
            "recall": round(float(recall_score(y_dev, th_preds)), 4),
            "f1": round(th_f1, 4),
            "confusion_matrix": {
                "tn": int(th_cm[0, 0]),
                "fp": int(th_cm[0, 1]),
                "fn": int(th_cm[1, 0]),
                "tp": int(th_cm[1, 1]),
            }
        })

    if classification_threshold is None:
        classification_threshold = best_f1_thresh
    elif not 0.0 < classification_threshold < 1.0:
        raise ValueError("classification_threshold must be between 0 and 1.")

    result["classification_threshold"] = float(classification_threshold)

    # ── Step 6: Train on Development Set & Evaluate on Held-Out Test Set ──────
    _progress("Evaluating held-out diagnostic cohort (not an independent test)", 50)

    dev_pipeline.fit(X_dev, y_dev)
    y_dev_proba = dev_pipeline.predict_proba(X_dev)[:, 1]
    result["auc_train"]   = round(float(roc_auc_score(y_dev, y_dev_proba)), 4)
    result["overfit_gap"] = round(float(result["auc_train"] - result["auc_cv"]), 4)

    # Held-out evaluation
    y_test_proba = dev_pipeline.predict_proba(X_test)[:, 1]
    y_test_pred  = (y_test_proba >= classification_threshold).astype(int)

    result["auc_test"]      = round(float(roc_auc_score(y_test, y_test_proba)), 4)
    result["pr_auc_test"]   = round(float(average_precision_score(y_test, y_test_proba)), 4)
    result["accuracy_test"] = round(float(accuracy_score(y_test, y_test_pred)), 4)
    result["precision_test"]= round(float(precision_score(y_test, y_test_pred)), 4)
    result["recall_test"]   = round(float(recall_score(y_test, y_test_pred)), 4)
    result["f1_test"]       = round(float(f1_score(y_test, y_test_pred)), 4)

    cm = confusion_matrix(y_test, y_test_pred)
    result["confusion_matrix_test"] = {
        "tn": int(cm[0, 0]),
        "fp": int(cm[0, 1]),
        "fn": int(cm[1, 0]),
        "tp": int(cm[1, 1]),
    }

    fpr_oof, tpr_oof, _ = roc_curve(y_dev, oof_dev_probas)
    precision_oof, recall_oof, _ = precision_recall_curve(y_dev, oof_dev_probas)

    def _sample_curve(x_values, y_values, max_points=101):
        indexes = np.linspace(0, len(x_values) - 1, min(max_points, len(x_values)), dtype=int)
        return [
            [round(float(x_values[i]), 6), round(float(y_values[i]), 6)]
            for i in indexes
        ]

    result["evaluation"] = {
        "split_method": "StratifiedGroupKFold (disjoint customer holdout)" if groups is not None else "StratifiedKFold",
        "holdout_status": "historically_inspected_not_independent",
        "dev_rows": len(X_dev),
        "dev_customers": int(groups_dev.nunique()) if groups_dev is not None else len(X_dev),
        "test_rows": len(X_test),
        "test_customers": int(groups.iloc[test_idx].nunique()) if groups is not None else len(X_test),
        "test_churn_rate": round(float(y_test.mean()) * 100, 2),
        "dev_churn_rate": round(float(y_dev.mean()) * 100, 2),
        "held_out_roc_auc": result["auc_test"],
        "held_out_pr_auc": result["pr_auc_test"],
        "held_out_accuracy": result["accuracy_test"],
        "held_out_precision": result["precision_test"],
        "held_out_recall": result["recall_test"],
        "held_out_f1": result["f1_test"],
        "confusion_matrix": result["confusion_matrix_test"],
        "classification_threshold": classification_threshold,
        "optimal_f1_threshold_dev": best_f1_thresh,
        "validation_roc_auc_oof": round(float(roc_auc_score(y_dev, oof_dev_probas)), 4),
        "validation_pr_auc_oof": round(float(average_precision_score(y_dev, oof_dev_probas)), 4),
        "validation_accuracy": round(float(accuracy_score(y_dev, (oof_dev_probas >= classification_threshold).astype(int))), 4),
        "validation_precision": round(float(precision_score(y_dev, (oof_dev_probas >= classification_threshold).astype(int))), 4),
        "validation_recall": round(float(recall_score(y_dev, (oof_dev_probas >= classification_threshold).astype(int))), 4),
        "validation_f1": round(float(f1_score(y_dev, (oof_dev_probas >= classification_threshold).astype(int))), 4),
        "validation_confusion_matrix": {
            "tn": int(confusion_matrix(y_dev, (oof_dev_probas >= classification_threshold).astype(int))[0, 0]),
            "fp": int(confusion_matrix(y_dev, (oof_dev_probas >= classification_threshold).astype(int))[0, 1]),
            "fn": int(confusion_matrix(y_dev, (oof_dev_probas >= classification_threshold).astype(int))[1, 0]),
            "tp": int(confusion_matrix(y_dev, (oof_dev_probas >= classification_threshold).astype(int))[1, 1]),
        },
        "validation_roc_curve": _sample_curve(fpr_oof, tpr_oof),
        "validation_precision_recall_curve": _sample_curve(recall_oof[::-1], precision_oof[::-1]),
        "row_cv_roc_auc": f"{result['auc_cv_row']} +/- {result['auc_cv_row_std']}",
        "group_cv_roc_auc": f"{result['auc_cv_group']} +/- {result['auc_cv_group_std']}" if result.get("auc_cv_group") else None,
        "in_sample_train_roc_auc": result["auc_train"],
        "overfitting_gap": result["overfit_gap"],
        "threshold_analysis": threshold_curve,
    }

    # ── Step 7: Train / Serialize Final Model ──────────────────────────────────
    if fit_scope == "dev":
        _progress("Serializing leak-free model fitted on development cohort", 70)
        final_pipeline = dev_pipeline
    else:
        _progress("Training final production pipeline on full cohort", 70)
        full_class_weight = _get_scale_pos_weight(float(y.mean()))
        full_xgb_params = xgb_params.copy()
        full_xgb_params["scale_pos_weight"] = full_class_weight

        final_pipeline = Pipeline([
            ("preprocessor", preprocessor),
            ("model",        XGBClassifier(**full_xgb_params))
        ])
        final_pipeline.fit(X, y)

    # ── Step 8: Extract post-OHE feature names ────────────────────────────────
    _progress("Extracting feature names", 80)

    feature_order = _get_feature_names(final_pipeline, numeric_cols, cat_cols)
    result["feature_order"] = feature_order

    # ── Step 9: Compute SHAP ──────────────────────────────────────────────────
    _progress("Computing SHAP values", 85)

    X_shap_source = X_dev if fit_scope == "dev" else X
    X_transformed = final_pipeline.named_steps["preprocessor"].transform(X_shap_source)
    xgb_model     = final_pipeline.named_steps["model"]

    explainer = shap.TreeExplainer(xgb_model)

    # For large datasets, sample for SHAP computation
    if len(X_transformed) > 2000:
        idx_sample   = np.random.choice(len(X_transformed), 2000, replace=False)
        shap_values  = explainer.shap_values(X_transformed[idx_sample])
    else:
        shap_values = explainer.shap_values(X_transformed)

    # Global feature importance: mean absolute SHAP
    mean_shap = np.abs(shap_values).mean(axis=0)

    feature_importance = {
        feature_order[i]: round(float(mean_shap[i]), 6)
        for i in range(len(feature_order))
    }
    feature_importance = dict(
        sorted(feature_importance.items(), key=lambda x: x[1], reverse=True)
    )
    result["feature_importance"] = feature_importance

    # ── Step 10: Save all artifacts ───────────────────────────────────────────
    _progress("Saving artifacts", 95)

    _save_artifacts(
        artifacts_dir  = artifacts_dir,
        pipeline       = final_pipeline,
        explainer      = explainer,
        feature_order  = feature_order,
        feature_importance = feature_importance,
        drift_reference = _build_drift_reference(
            X_dev if fit_scope == "dev" else X,
            numeric_cols,
            cat_cols,
        ),
        schema         = schema,
        result         = result,
        xgb_params     = xgb_params,
        model_version  = model_version,
        classification_threshold = classification_threshold,
        fit_scope      = fit_scope,
    )

    # ── Step 11: Done ─────────────────────────────────────────────────────────
    result["duration_seconds"] = round(time.time() - start_time, 1)
    _progress("Training complete", 100)

    return result


# ─── Artifact Saving ───────────────────────────────────────────────────────────

def _save_artifacts(
    artifacts_dir: Path,
    pipeline,
    explainer,
    feature_order: list,
    feature_importance: dict,
    drift_reference: dict,
    schema: dict,
    result: dict,
    xgb_params: dict,
    model_version: str = "3.0.0-groupcv-regularized",
    classification_threshold: Optional[float] = None,
    fit_scope: str = "dev",
):
    # 1. Full sklearn pipeline
    joblib.dump(pipeline, artifacts_dir / "churn_pipeline.joblib")

    # 2. SHAP explainer
    joblib.dump(explainer, artifacts_dir / "shap_explainer.joblib")

    # 3. Feature order (post-OHE)
    with open(artifacts_dir / "feature_order.json", "w") as f:
        json.dump(feature_order, f, indent=2)

    # 4. Feature importance
    with open(artifacts_dir / "feature_importance.json", "w") as f:
        json.dump(feature_importance, f, indent=2)

    with open(artifacts_dir / "drift_reference.json", "w") as f:
        json.dump(drift_reference, f, indent=2)

    # 5. Schema
    from utils.schema_inferrer import save_schema
    save_schema(schema, artifacts_dir)

    # 6. Model metadata with genuine held-out evaluation
    metadata = {
        "dataset_name":       result["dataset_name"],
        "dataset_hash":       result["dataset_hash"],
        "model_version":      model_version,
        "evaluation_date":    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "n_rows":             result["n_rows"],
        "n_features_raw":     result["n_features"],
        "n_features_post_ohe": len(feature_order),
        "churn_rate":         result["churn_rate"],
        "best_model":         "XGBoost Classifier + TreeSHAP",
        # Top-level metrics for dashboard and backward compatibility
        "auc_cv":             result["auc_cv"],
        "auc_cv_std":         result.get("auc_cv_std"),
        "auc_cv_row":         result.get("auc_cv_row"),
        "auc_cv_row_std":     result.get("auc_cv_row_std"),
        "auc_cv_group":       result.get("auc_cv_group"),
        "auc_cv_group_std":   result.get("auc_cv_group_std"),
        "auc_train":          result["auc_train"],
        "auc_test":           result["auc_test"],
        "accuracy_test":      result.get("accuracy_test"),
        "precision_test":     result.get("precision_test"),
        "recall_test":        result.get("recall_test"),
        "f1_test":            result.get("f1_test"),
        "pr_auc_test":        result.get("pr_auc_test"),
        "confusion_matrix_test": result.get("confusion_matrix_test"),
        "classification_threshold": classification_threshold,
        "fit_scope":          fit_scope,
        "overfit_gap":        result.get("overfit_gap"),
        "xgb_params":         xgb_params,
        "class_balance":      schema.get("class_balance"),
        "warnings":           result["warnings"],
        "evaluation":         result.get("evaluation", {}),
    }
    with open(artifacts_dir / "model_metadata.json", "w") as f:
        json.dump(metadata, f, indent=2)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _get_scale_pos_weight(churn_rate: float) -> float:
    """
    XGBoost scale_pos_weight = n_negative / n_positive.
    For 16.84% churn: (1 - 0.1684) / 0.1684 ≈ 4.94
    """
    if churn_rate <= 0 or churn_rate >= 1:
        return 1.0
    return round((1 - churn_rate) / churn_rate, 4)


def _build_drift_reference(X: pd.DataFrame, numeric_cols: list, cat_cols: list) -> dict:
    """Persist training-cohort distributions used by population-stability monitoring."""
    reference = {}
    for column in numeric_cols:
        values = pd.to_numeric(X[column], errors="coerce").to_numpy(dtype=float)
        finite = values[np.isfinite(values)]
        if finite.size == 0:
            continue
        edges = np.unique(np.quantile(finite, np.linspace(0.0, 1.0, 11)))
        if edges.size < 2:
            edges = np.array([finite[0] - 0.5, finite[0] + 0.5])
        counts, edges = np.histogram(finite, bins=edges)
        reference[column] = {
            "type": "numeric",
            "bin_edges": [float(value) for value in edges],
            "proportions": (counts / finite.size).tolist(),
            "missing_proportion": float(1.0 - finite.size / len(values)),
            "mean": float(finite.mean()),
            "std": float(finite.std()),
            "sample_count": int(finite.size),
        }

    for column in cat_cols:
        values = X[column]
        counts = values.value_counts(dropna=True, normalize=True)
        reference[column] = {
            "type": "categorical",
            "proportions": {str(key): float(value) for key, value in counts.items()},
            "missing_proportion": float(values.isna().mean()),
            "sample_count": int(values.notna().sum()),
        }
    return reference


def _get_feature_names(pipeline: Pipeline, numeric_cols: list, cat_cols: list) -> list:
    """
    Extract post-OHE feature names from the fitted pipeline.
    Returns ordered list matching the transformed feature matrix columns.
    """
    preprocessor = pipeline.named_steps["preprocessor"]
    feature_names = list(numeric_cols)  # numeric cols keep their names

    if cat_cols:
        ohe = preprocessor.named_transformers_["cat"].named_steps["ohe"]
        ohe_names = ohe.get_feature_names_out(cat_cols).tolist()
        feature_names += ohe_names

    return feature_names


# ─── Artifact Loader ───────────────────────────────────────────────────────────

def load_artifacts(artifacts_dir: Path) -> dict:
    """
    Load all artifacts from a model directory.
    Returns dict with keys: pipeline, explainer, feature_order,
                            feature_importance, schema, metadata
    Raises FileNotFoundError if required artifacts are missing.
    """
    artifacts_dir = Path(artifacts_dir)
    required = ["churn_pipeline.joblib", "feature_order.json"]

    for f in required:
        if not (artifacts_dir / f).exists():
            raise FileNotFoundError(
                f"Required artifact '{f}' not found in {artifacts_dir}. "
                f"Please train the model first."
            )

    artifacts = {}

    artifacts["pipeline"] = joblib.load(artifacts_dir / "churn_pipeline.joblib")

    explainer_path = artifacts_dir / "shap_explainer.joblib"
    if explainer_path.exists():
        try:
            artifacts["explainer"] = joblib.load(explainer_path)
        except Exception:
            try:
                model = artifacts["pipeline"].named_steps.get("model")
                artifacts["explainer"] = shap.TreeExplainer(model) if model else None
            except Exception:
                artifacts["explainer"] = None
    else:
        artifacts["explainer"] = None

    with open(artifacts_dir / "feature_order.json") as f:
        artifacts["feature_order"] = json.load(f)

    fi_path = artifacts_dir / "feature_importance.json"
    if fi_path.exists():
        with open(fi_path) as f:
            artifacts["feature_importance"] = json.load(f)
    else:
        artifacts["feature_importance"] = {}

    schema_path = artifacts_dir / "schema.json"
    if schema_path.exists():
        with open(schema_path) as f:
            artifacts["schema"] = json.load(f)
    else:
        artifacts["schema"] = {}

    meta_path = artifacts_dir / "model_metadata.json"
    if meta_path.exists():
        with open(meta_path) as f:
            artifacts["metadata"] = json.load(f)
    else:
        artifacts["metadata"] = {}

    return artifacts