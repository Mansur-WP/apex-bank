# Apex Bank local risk-scoring starter

This folder contains a small, standalone baseline. It generates reproducible
synthetic transfers, trains a scikit-learn pipeline, and offers a local scorer
with a deterministic rules fallback.

## Setup and run (PowerShell from the repository root)

Create a Python virtual environment if `.venv` does not already exist:

```powershell
py -3.12 -m venv .venv
```

Install the ML dependencies and generate the model and metadata:

```powershell
.\.venv\Scripts\python.exe -m pip install -r ml\requirements.txt
.\.venv\Scripts\python.exe ml\train_model.py
.\.venv\Scripts\python.exe ml\demo_predict.py
```

The training script uses a fixed random seed and writes
`ml\artifacts\fraud_model_v1.joblib` and `ml\artifacts\metadata.json`.
Retraining replaces these versioned local artifacts. The scorer loads the
artifact once per process; restart a Python process after retraining to use the
new file. The dependency versions are pinned because serialized scikit-learn
models should be used with the same library versions that trained them.

## Feature order

The required feature contract is:

1. `amount` — transfer amount in Naira.
2. `amount_to_balance_ratio` — amount divided by the sender's available balance.
3. `amount_vs_avg_ratio` — amount divided by the sender's prior average transfer.
4. `is_new_recipient` — boolean or `0`/`1`.
5. `tx_count_last_10m` — number of recent transfers in the prior ten minutes.

`scorer.py` validates the exact feature keys, builds the model input using this
order, and checks that the artifact and metadata declare the same ordered list.
All numeric features must be finite and non-negative; the recent count must be
an integer. The caller must compute ratios from information available at
decision time. A zero/missing balance or average needs an explicit upstream
policy; this starter intentionally does not guess those values.

The demo decision bands are `ALLOW` below `0.30`, `REVIEW` from `0.30` up to
but not including `0.70`, and `BLOCK` at `0.70` or higher.

## Important limitations

The training labels come from synthetic scenario types, not confirmed fraud.
Precision and recall only measure agreement with those generated labels and do
not demonstrate real-world effectiveness. The examples, model, and rules are
for development and learning, not production financial controls.

`score_transfer()` returns a score, suggested decision, reasons, and model
version. It does **not** integrate with Django transfer execution, approve or
reject an actual transfer, or change any account balance or ledger entry. Treat
it as an advisory-only component until real, reviewed labels, validated
point-in-time features, monitoring, and a separately approved decision policy
exist.

The scorer emits a warning and uses deterministic rules if either artifact is
missing or cannot be loaded. Joblib model files use Python pickle mechanisms:
only load artifacts generated and controlled by a trusted source; never accept
model files from users or untrusted downloads.
