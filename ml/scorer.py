"""Local advisory transfer-risk scoring with a deterministic rules fallback."""

from __future__ import annotations

import json
import logging
import math
import warnings
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np


FEATURE_NAMES = (
    "amount",
    "amount_to_balance_ratio",
    "amount_vs_avg_ratio",
    "is_new_recipient",
    "tx_count_last_10m",
)
MODEL_VERSION = "fraud_model_v1"
FALLBACK_VERSION = "rules_v1"
ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_PATH = ARTIFACT_DIR / f"{MODEL_VERSION}.joblib"
METADATA_PATH = ARTIFACT_DIR / "metadata.json"
REVIEW_THRESHOLD = 0.30
BLOCK_THRESHOLD = 0.70

logger = logging.getLogger(__name__)


def _validated_row(features: dict[str, Any]) -> list[float]:
    if not isinstance(features, dict):
        raise TypeError("features must be a dictionary.")

    missing = set(FEATURE_NAMES) - features.keys()
    unexpected = features.keys() - set(FEATURE_NAMES)
    if missing or unexpected:
        details = []
        if missing:
            details.append(f"missing: {', '.join(sorted(missing))}")
        if unexpected:
            details.append(f"unexpected: {', '.join(sorted(unexpected))}")
        raise ValueError(f"Feature schema mismatch ({'; '.join(details)}).")

    row: list[float] = []
    for name in FEATURE_NAMES:
        value = features[name]
        if name == "is_new_recipient":
            if value not in (False, True, 0, 1):
                raise ValueError("is_new_recipient must be boolean or 0/1.")
            numeric_value = float(value)
        else:
            if isinstance(value, bool):
                raise ValueError(f"{name} must be a number, not a boolean.")
            try:
                numeric_value = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{name} must be numeric.") from exc

        if not math.isfinite(numeric_value) or numeric_value < 0:
            raise ValueError(f"{name} must be a finite, non-negative number.")
        row.append(numeric_value)

    if row[4] != int(row[4]):
        raise ValueError("tx_count_last_10m must be a whole number.")
    return row


def _load_model() -> tuple[Any, str] | None:
    try:
        if not MODEL_PATH.is_file() or not METADATA_PATH.is_file():
            raise FileNotFoundError(
                f"Expected both {MODEL_PATH.name} and {METADATA_PATH.name}."
            )

        metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
        if metadata.get("model_version") != MODEL_VERSION:
            raise ValueError("Model metadata version does not match this scorer.")
        if metadata.get("feature_names") != list(FEATURE_NAMES):
            raise ValueError("Model metadata feature order does not match this scorer.")

        artifact = joblib.load(MODEL_PATH)
        if not isinstance(artifact, dict):
            raise ValueError("Model artifact must be a model bundle.")
        if artifact.get("model_version") != MODEL_VERSION:
            raise ValueError("Model artifact version does not match this scorer.")
        if artifact.get("feature_names") != list(FEATURE_NAMES):
            raise ValueError("Model artifact feature order does not match this scorer.")

        pipeline = artifact.get("pipeline")
        if pipeline is None or not callable(getattr(pipeline, "predict_proba", None)):
            raise ValueError("Model artifact does not contain a probability classifier.")
        return pipeline, MODEL_VERSION
    except Exception as exc:
        warnings.warn(
            f"Fraud model unavailable ({exc}); using deterministic rules.",
            RuntimeWarning,
            stacklevel=2,
        )
        logger.warning("Fraud model unavailable; using rules fallback: %s", exc)
        return None


@lru_cache(maxsize=1)
def _cached_model() -> tuple[Any, str] | None:
    """Load the artifact once per Python process."""
    return _load_model()


def _decision(risk_score: float) -> str:
    if risk_score >= BLOCK_THRESHOLD:
        return "BLOCK"
    if risk_score >= REVIEW_THRESHOLD:
        return "REVIEW"
    return "ALLOW"


def _risk_reasons(row: list[float]) -> list[str]:
    amount, balance_ratio, average_ratio, new_recipient, recent_count = row
    reasons = []
    if amount >= 250_000:
        reasons.append("The transfer amount is unusually large.")
    if balance_ratio >= 0.30:
        reasons.append("The transfer uses a large share of the available balance.")
    if average_ratio >= 2.5:
        reasons.append("The amount is much higher than the customer's usual average.")
    if new_recipient:
        reasons.append("This is a new recipient.")
    if recent_count >= 3:
        reasons.append("Multiple transfers occurred in the previous 10 minutes.")
    if not reasons:
        reasons.append("No strong risk indicators were found in the supplied features.")
    return reasons


def _rules_score(row: list[float]) -> float:
    amount, balance_ratio, average_ratio, new_recipient, recent_count = row
    score = 0.0

    if amount >= 1_000_000:
        score += 0.12
    elif amount >= 250_000:
        score += 0.05

    if balance_ratio >= 0.80:
        score += 0.28
    elif balance_ratio >= 0.50:
        score += 0.17
    elif balance_ratio >= 0.30:
        score += 0.08

    if average_ratio >= 8:
        score += 0.23
    elif average_ratio >= 4:
        score += 0.15
    elif average_ratio >= 2.5:
        score += 0.08

    if new_recipient:
        score += 0.10

    if recent_count >= 8:
        score += 0.35
    elif recent_count >= 5:
        score += 0.24
    elif recent_count >= 3:
        score += 0.12

    return min(score, 1.0)


def score_transfer(features: dict[str, Any]) -> dict[str, Any]:
    """Score one transfer; this result is advisory and never moves money."""
    row = _validated_row(features)
    loaded_model = _cached_model()

    if loaded_model is None:
        risk_score = _rules_score(row)
        model_version = FALLBACK_VERSION
    else:
        pipeline, model_version = loaded_model
        probabilities = pipeline.predict_proba(np.asarray([row], dtype=float))[0]
        classes = list(pipeline.classes_)
        try:
            suspicious_index = classes.index(1)
        except ValueError as exc:
            raise ValueError("Loaded model has no suspicious class (label 1).") from exc
        risk_score = float(probabilities[suspicious_index])

    risk_score = min(max(risk_score, 0.0), 1.0)
    return {
        "risk_score": round(risk_score, 4),
        "decision": _decision(risk_score),
        "reasons": _risk_reasons(row),
        "model_version": model_version,
    }
