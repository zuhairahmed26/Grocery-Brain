from __future__ import annotations

"""Leakage-conscious baseline forecasting utilities.

The supplied inventory CSV has no dated sales target, so it cannot be used to
fit or evaluate a time-based demand forecast. These functions accept dated
sales observations once transaction history is available.
"""

from datetime import date, datetime
from math import sqrt
from typing import Sequence

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score


class InsufficientSalesHistory(ValueError):
    """Raised when dated observations cannot support temporal evaluation."""


def analyze_source_dataset(path) -> dict:
    frame = pd.read_csv(path)
    date_columns = ["date_received", "last_order_date", "expiration_date"]
    dates = {column: pd.to_datetime(frame[column], errors="coerce") for column in date_columns}
    return {
        "rows": int(len(frame)), "columns": list(frame.columns),
        "missing_by_column": {key: int(value) for key, value in frame.isna().sum().items()},
        "duplicate_rows": int(frame.duplicated().sum()),
        "sales_history_available": False,
        "limitation": "sales_volume has no observation date or defined horizon; inventory dates are not dated sales observations",
        "date_ranges": {key: {"min": value.min().date().isoformat(), "max": value.max().date().isoformat(),
                              "invalid": int(value.isna().sum())} for key, value in dates.items()},
        "date_order_issues": {
            "received_after_last_order": int((dates["date_received"] > dates["last_order_date"]).sum()),
            "last_order_after_expiration": int((dates["last_order_date"] > dates["expiration_date"]).sum()),
        },
    }


def evaluate_naive_time_baseline(observations: Sequence[tuple[date | datetime, float]], test_fraction: float = 0.2) -> dict:
    """Chronologically hold out the last observations and predict train mean."""
    if not 0.1 <= test_fraction <= 0.5:
        raise ValueError("test_fraction must be between 0.1 and 0.5")
    ordered = sorted((pd.Timestamp(day), float(value)) for day, value in observations)
    if len(ordered) < 10 or any(not np.isfinite(value) or value < 0 for _, value in ordered):
        raise InsufficientSalesHistory("At least 10 non-negative dated sales observations are required")
    split = int(len(ordered) * (1 - test_fraction))
    train, test = ordered[:split], ordered[split:]
    if not train or not test or train[-1][0] >= test[0][0]:
        raise InsufficientSalesHistory("A non-empty chronological train/test split is required")
    prediction = float(np.mean([value for _, value in train]))
    actual = np.asarray([value for _, value in test], dtype=float)
    predicted = np.full_like(actual, prediction)
    return {
        "model": "training_mean_baseline", "split": "chronological",
        "train_count": len(train), "test_count": len(test),
        "train_end": train[-1][0].date().isoformat(), "test_start": test[0][0].date().isoformat(),
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(sqrt(mean_squared_error(actual, predicted))),
        "r2": float(r2_score(actual, predicted)) if len(actual) > 1 else None,
        "next_prediction": prediction,
    }
