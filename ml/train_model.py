"""Train a reproducible synthetic Apex Bank transfer-risk baseline."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

if __package__:
    from .scorer import FEATURE_NAMES, MODEL_VERSION
else:
    from scorer import FEATURE_NAMES, MODEL_VERSION


RANDOM_SEED = 20261222
SAMPLE_COUNT = 12_000
SUSPICIOUS_RATE = 0.12
OUTPUT_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_PATH = OUTPUT_DIR / f"{MODEL_VERSION}.joblib"
METADATA_PATH = OUTPUT_DIR / "metadata.json"


def _clipped_lognormal(
    rng: np.random.Generator,
    median: float,
    sigma: float,
    minimum: float,
    maximum: float,
) -> float:
    value = float(rng.lognormal(np.log(median), sigma))
    return float(np.clip(value, minimum, maximum))


def _normal_transfer(rng: np.random.Generator) -> list[float]:
    amount = _clipped_lognormal(rng, 18_000, 0.85, 100, 500_000)
    balance = _clipped_lognormal(rng, 250_000, 0.9, 3_000, 8_000_000)
    balance = max(balance, amount / float(rng.uniform(0.05, 0.80)))
    average_amount = _clipped_lognormal(rng, 20_000, 0.75, 500, 300_000)
    return [
        amount,
        min(amount / balance, 5.0),
        min(amount / average_amount, 40.0),
        float(rng.random() < 0.25),
        float(min(rng.poisson(0.7), 12)),
    ]


def _suspicious_transfer(rng: np.random.Generator) -> list[float]:
    scenario = rng.choice(("drain", "burst", "unusual"), p=(0.45, 0.35, 0.20))

    if scenario == "drain":
        amount = _clipped_lognormal(rng, 450_000, 0.9, 20_000, 5_000_000)
        balance_ratio = float(rng.uniform(0.65, 0.98))
        average_ratio = float(rng.uniform(4, 25))
        new_recipient = float(rng.random() < 0.72)
        recent_count = float(min(rng.poisson(2.5), 12))
    elif scenario == "burst":
        amount = _clipped_lognormal(rng, 30_000, 0.75, 1_000, 300_000)
        balance_ratio = float(rng.uniform(0.10, 0.80))
        average_ratio = float(rng.uniform(1, 5))
        new_recipient = float(rng.random() < 0.55)
        recent_count = float(rng.integers(5, 13))
    else:
        amount = _clipped_lognormal(rng, 220_000, 0.8, 10_000, 2_500_000)
        balance_ratio = float(rng.uniform(0.15, 0.60))
        average_ratio = float(rng.uniform(6, 25))
        new_recipient = float(rng.random() < 0.40)
        recent_count = float(min(rng.poisson(1.2), 8))

    return [
        amount,
        balance_ratio,
        average_ratio,
        new_recipient,
        recent_count,
    ]


def generate_synthetic_dataset(
    sample_count: int = SAMPLE_COUNT,
    seed: int = RANDOM_SEED,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate feature rows and illustrative labels with a fixed random seed."""
    if sample_count < 100:
        raise ValueError("sample_count must be at least 100.")

    rng = np.random.default_rng(seed)
    rows = []
    labels = []
    for _ in range(sample_count):
        suspicious = bool(rng.random() < SUSPICIOUS_RATE)
        row = (
            _suspicious_transfer(rng)
            if suspicious
            else _normal_transfer(rng)
        )
        label = int(suspicious)
        # A small amount of label noise reflects ambiguity in synthetic examples.
        if rng.random() < 0.03:
            label = 1 - label
        rows.append(row)
        labels.append(label)

    return np.asarray(rows, dtype=float), np.asarray(labels, dtype=int)


def _write_atomically(path: Path, writer) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.stem}.",
        suffix=path.suffix,
        dir=path.parent,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    try:
        writer(temporary_path)
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def main() -> None:
    features, labels = generate_synthetic_dataset()
    train_features, test_features, train_labels, test_labels = train_test_split(
        features,
        labels,
        test_size=0.20,
        random_state=RANDOM_SEED,
        stratify=labels,
    )

    pipeline = Pipeline(
        steps=[
            ("scale", StandardScaler()),
            (
                "classifier",
                RandomForestClassifier(
                    n_estimators=180,
                    max_depth=12,
                    min_samples_leaf=4,
                    random_state=RANDOM_SEED,
                    n_jobs=-1,
                ),
            ),
        ]
    )
    pipeline.fit(train_features, train_labels)
    predictions = pipeline.predict(test_features)
    precision = float(precision_score(test_labels, predictions, zero_division=0))
    recall = float(recall_score(test_labels, predictions, zero_division=0))
    matrix = confusion_matrix(test_labels, predictions, labels=[0, 1])
    true_negative, false_positive, false_negative, true_positive = (
        int(value) for value in matrix.ravel()
    )

    metadata = {
        "model_version": MODEL_VERSION,
        "feature_names": list(FEATURE_NAMES),
        "training": {
            "dataset": "reproducible synthetic Apex Bank transfer examples",
            "synthetic_label_note": (
                "Labels are generated from scenario types; they are not confirmed "
                "real-world fraud outcomes."
            ),
            "sample_count": int(len(labels)),
            "train_count": int(len(train_labels)),
            "test_count": int(len(test_labels)),
            "suspicious_rate": round(float(labels.mean()), 4),
            "random_seed": RANDOM_SEED,
            "classifier": "RandomForestClassifier",
            "sklearn_version": sklearn.__version__,
            "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        },
        "evaluation": {
            "positive_class": "suspicious",
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "confusion_matrix_labels": ["normal", "suspicious"],
            "confusion_matrix": matrix.tolist(),
            "true_negative": true_negative,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "true_positive": true_positive,
        },
    }
    artifact = {
        "model_version": MODEL_VERSION,
        "feature_names": list(FEATURE_NAMES),
        "pipeline": pipeline,
    }
    _write_atomically(MODEL_PATH, lambda path: joblib.dump(artifact, path))
    _write_atomically(
        METADATA_PATH,
        lambda path: path.write_text(
            json.dumps(metadata, indent=2) + "\n",
            encoding="utf-8",
        ),
    )

    print(f"Model: {MODEL_VERSION} ({sklearn.__version__})")
    print(f"Features, in required model order: {', '.join(FEATURE_NAMES)}")
    print(f"Generated synthetic examples: {len(labels):,}")
    print(f"Suspicious-class rate: {labels.mean():.1%}")
    print(f"Precision: {precision:.3f}")
    print(f"Recall:    {recall:.3f}")
    print("Confusion matrix (rows=actual [normal, suspicious], "
          "columns=predicted [normal, suspicious]):")
    print(matrix)
    print(
        f"False positives: {false_positive} normal transfers flagged suspicious. "
        "In a real system these can inconvenience legitimate customers or "
        "increase manual reviews."
    )
    print(
        f"False negatives: {false_negative} suspicious examples missed. "
        "In a real system these are the cases risk controls would fail to flag."
    )
    print(f"Saved model: {MODEL_PATH}")
    print(f"Saved metadata: {METADATA_PATH}")
    print("These metrics measure agreement with synthetic scenario labels, not "
          "real-world fraud performance.")


if __name__ == "__main__":
    main()
