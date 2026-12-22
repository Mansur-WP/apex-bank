"""Run three illustrative transfers through the local advisory scorer."""

from __future__ import annotations

import json
from pathlib import Path

if __package__:
    from .scorer import score_transfer
else:
    from scorer import score_transfer


SAMPLES = (
    (
        "Normal transfer",
        {
            "amount": 12_500,
            "amount_to_balance_ratio": 0.05,
            "amount_vs_avg_ratio": 0.9,
            "is_new_recipient": False,
            "tx_count_last_10m": 0,
        },
    ),
    (
        "Borderline transfer",
        {
            "amount": 120_000,
            "amount_to_balance_ratio": 0.30,
            "amount_vs_avg_ratio": 4.0,
            "is_new_recipient": True,
            "tx_count_last_10m": 4,
        },
    ),
    (
        "Obvious burst/drain",
        {
            "amount": 950_000,
            "amount_to_balance_ratio": 0.92,
            "amount_vs_avg_ratio": 14.0,
            "is_new_recipient": True,
            "tx_count_last_10m": 8,
        },
    ),
)


def main() -> None:
    for label, features in SAMPLES:
        prediction = score_transfer(features)
        print(f"\n{label}")
        print(f"Features: {json.dumps(features, ensure_ascii=False)}")
        print(json.dumps(prediction, indent=2, ensure_ascii=False))

    print(
        "\nAdvisory only: these predictions do not approve, reject, or move funds."
    )


if __name__ == "__main__":
    main()
