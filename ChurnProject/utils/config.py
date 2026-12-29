"""
utils/config.py

Single source of truth for paths and model store configuration.
No longer hardcodes feature names — those come from schema.json per model.
"""

import os
import uuid
from pathlib import Path

# ─── Project root ──────────────────────────────────────────────────────────────
BASE_DIR       = Path(__file__).resolve().parent.parent
ARTIFACTS_BASE = BASE_DIR / "artifacts"
DATA_DIR       = BASE_DIR / "data"

# ─── Default model (existing E-Commerce model) ────────────────────────────────
DEFAULT_MODEL_DIR  = ARTIFACTS_BASE / "b139e4227328"
DEFAULT_MODEL_HASH = "b139e4227328"

# ─── Model store ──────────────────────────────────────────────────────────────
# Each trained model lives in ARTIFACTS_BASE / {dataset_hash}/
# The active model is tracked in ARTIFACTS_BASE / active_model.txt

ACTIVE_MODEL_FILE = ARTIFACTS_BASE / "active_model.txt"


def sanitize_model_id(model_id: str) -> str:
    """Validate that model_id contains only safe path characters and no directory traversal."""
    clean = (model_id or "").strip()
    if not clean:
        raise ValueError("model_id cannot be empty")
    if any(char in clean for char in ["/", "\\", "\0"]):
        raise ValueError(f"Invalid characters in model_id: '{clean}'")
    if ".." in clean:
        raise ValueError(f"Directory traversal detected in model_id: '{clean}'")

    # Ensure resolved path is strictly within ARTIFACTS_BASE
    resolved = (ARTIFACTS_BASE / clean).resolve()
    artifacts_resolved = ARTIFACTS_BASE.resolve()
    try:
        resolved.relative_to(artifacts_resolved)
    except ValueError:
        raise ValueError(f"Path traversal detected in model_id: '{clean}'")

    return clean


def get_active_model_dir() -> Path:
    """
    Returns the directory of the currently active model.
    Falls back to DEFAULT_MODEL_DIR if no active model is set.
    """
    if ACTIVE_MODEL_FILE.exists():
        try:
            model_id = ACTIVE_MODEL_FILE.read_text(encoding="utf-8").strip()
            clean_id = sanitize_model_id(model_id)
            candidate = ARTIFACTS_BASE / clean_id
            if candidate.exists() and candidate.is_dir():
                return candidate
        except Exception:
            pass
    return DEFAULT_MODEL_DIR


def set_active_model(model_id: str):
    """
    Safely and atomically set the active model marker by writing to a temporary file
    on the same volume and replacing active_model.txt via os.replace.
    Prevents partial writes or corrupted active_model.txt.
    """
    clean_id = sanitize_model_id(model_id)
    ARTIFACTS_BASE.mkdir(parents=True, exist_ok=True)
    temp_file = ARTIFACTS_BASE / f".active_model_{uuid.uuid4().hex}.tmp"
    try:
        with open(temp_file, "w", encoding="utf-8") as f:
            f.write(clean_id + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_file, ACTIVE_MODEL_FILE)
    finally:
        if temp_file.exists():
            try:
                temp_file.unlink()
            except OSError:
                pass


def get_model_dir(model_id: str) -> Path:
    """Return the artifact directory for a given model_id."""
    return ARTIFACTS_BASE / model_id


def list_available_models() -> list:
    """
    List all available trained models in the artifacts directory.
    Returns list of dicts with id, name, hash, auc_cv.
    """
    import json
    models = []
    for d in sorted(ARTIFACTS_BASE.iterdir()):
        if not d.is_dir():
            continue
        meta_path = d / "model_metadata.json"
        if not meta_path.exists():
            continue
        try:
            meta = json.loads(meta_path.read_text())
            models.append({
                "id":           d.name,
                "dataset_name": meta.get("dataset_name", d.name),
                "dataset_hash": meta.get("dataset_hash", d.name),
                "auc_cv":       meta.get("auc_cv"),
                "n_rows":       meta.get("n_rows"),
                "churn_rate":   meta.get("churn_rate"),
            })
        except Exception:
            continue
    return models