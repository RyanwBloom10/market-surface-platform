"""Financial timeseries indicators and volatility surface transformations."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class PerformanceMetrics:
    last_close: float
    period_return_pct: float
    annualized_vol_pct: float
    max_drawdown_pct: float
    avg_daily_volume: float


def enrich_timeseries(
    df: pd.DataFrame,
    short_window: int = 20,
    long_window: int = 50,
    bb_window: int = 20,
    bb_std: float = 2.0,
) -> pd.DataFrame:
    """Compute SMA, EMA, Bollinger Bands, daily returns, and rolling volatility."""
    out = df.copy()
    out["daily_return"] = out["close"].pct_change()
    out["sma_short"] = out["close"].rolling(window=short_window, min_periods=1).mean()
    out["ema_long"] = out["close"].ewm(span=long_window, adjust=False).mean()

    bb_mid = out["close"].rolling(window=bb_window, min_periods=1).mean()
    bb_sigma = out["close"].rolling(window=bb_window, min_periods=1).std().fillna(0.0)
    out["bb_upper"] = bb_mid + bb_std * bb_sigma
    out["bb_lower"] = bb_mid - bb_std * bb_sigma

    out["rolling_vol_pct"] = (
        out["daily_return"].rolling(window=20, min_periods=5).std() * np.sqrt(252) * 100.0
    )
    out["cum_max"] = out["close"].cummax()
    out["drawdown_pct"] = ((out["close"] - out["cum_max"]) / out["cum_max"]) * 100.0
    return out


def compute_metrics(df: pd.DataFrame) -> PerformanceMetrics:
    """Calculate summary KPIs for a filtered OHLCV window."""
    if df.empty:
        return PerformanceMetrics(0.0, 0.0, 0.0, 0.0, 0.0)

    first_close = float(df["close"].iloc[0])
    last_close = float(df["close"].iloc[-1])
    period_return_pct = ((last_close - first_close) / first_close) * 100.0 if first_close else 0.0

    daily_returns = df["close"].pct_change().dropna()
    ann_vol = float(daily_returns.std() * np.sqrt(252) * 100.0) if len(daily_returns) > 1 else 0.0
    if np.isnan(ann_vol):
        ann_vol = 0.0

    running_peak = df["close"].cummax()
    drawdowns = (df["close"] - running_peak) / running_peak
    max_dd_pct = float(drawdowns.min() * 100.0) if not drawdowns.empty else 0.0

    return PerformanceMetrics(
        last_close=round(last_close, 2),
        period_return_pct=round(period_return_pct, 2),
        annualized_vol_pct=round(ann_vol, 2),
        max_drawdown_pct=round(max_dd_pct, 2),
        avg_daily_volume=round(float(df["volume"].mean()), 0),
    )


def pivot_vol_surface(df: pd.DataFrame) -> pd.DataFrame:
    """Pivot long-form implied volatility data into an (expiry x moneyness) matrix."""
    return df.pivot(index="expiry_days", columns="moneyness", values="implied_vol").sort_index()
