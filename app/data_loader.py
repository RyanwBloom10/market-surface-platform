"""Startup CSV ingestion and schema validation."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

TIMESERIES_REQUIRED_COLS = {"date", "open", "high", "low", "close", "volume"}
VOL_SURFACE_REQUIRED_COLS = {"expiry_days", "strike", "moneyness", "implied_vol"}


@dataclass(frozen=True)
class DatasetBundle:
    timeseries: pd.DataFrame
    vol_surface: pd.DataFrame
    timeseries_path: str
    vol_surface_path: str
    load_ms: float


class DataValidationError(ValueError):
    """Raised when an input CSV violates the expected schema."""


def _validate_columns(df: pd.DataFrame, required: set[str], name: str) -> None:
    missing = required - set(df.columns)
    if missing:
        raise DataValidationError(f"{name} missing required columns: {sorted(missing)}")
    if df.empty:
        raise DataValidationError(f"{name} CSV is empty")


def load_timeseries_csv(path: str | Path) -> pd.DataFrame:
    """Load and validate an OHLCV timeseries CSV."""
    csv_path = Path(path)
    if not csv_path.is_file():
        raise FileNotFoundError(f"Timeseries CSV not found: {csv_path}")

    df = pd.read_csv(csv_path)
    _validate_columns(df, TIMESERIES_REQUIRED_COLS, "Timeseries")

    df["date"] = pd.to_datetime(df["date"], errors="raise")
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="raise")

    if df["date"].isna().any() or df[["open", "high", "low", "close", "volume"]].isna().any().any():
        raise DataValidationError("Timeseries has missing date or numeric values")

    if (df["high"] < df[["open", "close", "low"]].max(axis=1)).any():
        raise DataValidationError("Timeseries high is below open, close, or low")
    if (df["low"] > df[["open", "close", "high"]].min(axis=1)).any():
        raise DataValidationError("Timeseries low is above open, close, or high")

    return df.sort_values("date").reset_index(drop=True)


def load_vol_surface_csv(path: str | Path) -> pd.DataFrame:
    """Load and validate an implied volatility surface CSV."""
    csv_path = Path(path)
    if not csv_path.is_file():
        raise FileNotFoundError(f"Volatility surface CSV not found: {csv_path}")

    df = pd.read_csv(csv_path)
    _validate_columns(df, VOL_SURFACE_REQUIRED_COLS, "Volatility surface")

    for col in ("expiry_days", "strike", "moneyness", "implied_vol"):
        df[col] = pd.to_numeric(df[col], errors="raise")

    if df[["expiry_days", "strike", "moneyness", "implied_vol"]].isna().any().any():
        raise DataValidationError("Volatility surface has missing numeric values")

    if (df["implied_vol"] <= 0).any():
        raise DataValidationError("Volatility surface implied_vol must be positive")
    if df.duplicated(subset=["expiry_days", "moneyness"]).any():
        raise DataValidationError("Volatility surface has duplicate expiry/moneyness rows")

    return df.sort_values(["expiry_days", "moneyness"]).reset_index(drop=True)


def load_all_datasets() -> DatasetBundle:
    """Load both startup datasets using environment-configurable paths."""
    ts_path = os.getenv("TIMESERIES_CSV_PATH", "data/vod_l_timeseries.csv")
    vs_path = os.getenv("VOL_SURFACE_CSV_PATH", "data/vol_surface.csv")

    start = time.perf_counter()
    ts_df = load_timeseries_csv(ts_path)
    vs_df = load_vol_surface_csv(vs_path)
    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)

    return DatasetBundle(
        timeseries=ts_df,
        vol_surface=vs_df,
        timeseries_path=ts_path,
        vol_surface_path=vs_path,
        load_ms=elapsed_ms,
    )
