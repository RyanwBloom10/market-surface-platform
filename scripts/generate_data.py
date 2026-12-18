"""Generate deterministic VOD.L OHLCV and implied volatility surface CSVs."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def generate_vod_timeseries(output_path: Path, n_days: int = 520, seed: int = 42) -> None:
    """Generate a realistic synthetic VOD.L (pence) daily OHLCV dataset."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end="2026-12-16", periods=n_days)

    dt = 1.0 / 252.0
    mu = 0.04
    sigma = 0.24
    shocks = rng.normal((mu - 0.5 * sigma**2) * dt, sigma * np.sqrt(dt), size=n_days)

    prices = np.empty(n_days)
    prices[0] = 71.50
    for i in range(1, n_days):
        reversion = 0.008 * (74.0 - prices[i - 1]) / 74.0
        prices[i] = max(45.0, prices[i - 1] * np.exp(shocks[i] + reversion))

    opens = np.empty(n_days)
    opens[0] = prices[0] * (1.0 + float(rng.normal(0, 0.003)))
    opens[1:] = prices[:-1] * (1.0 + rng.normal(0, 0.003, size=n_days - 1))

    intraday_range = np.abs(rng.normal(0.011, 0.005, size=n_days))
    highs = np.maximum(opens, prices) * (1.0 + intraday_range * 0.6)
    lows = np.minimum(opens, prices) * (1.0 - intraday_range * 0.6)

    abs_ret = np.abs(np.diff(prices, prepend=prices[0]) / prices)
    base_vol = rng.lognormal(mean=17.9, sigma=0.35, size=n_days)
    volumes = (base_vol * (1.0 + 18.0 * abs_ret)).astype(int)

    rounded_open = np.round(opens, 2)
    rounded_close = np.round(prices, 2)
    rounded_high = np.round(highs, 2)
    rounded_low = np.round(lows, 2)
    rounded_high = np.maximum(rounded_high, np.maximum(rounded_open, rounded_close))
    rounded_low = np.minimum(rounded_low, np.minimum(rounded_open, rounded_close))

    df = pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "open": rounded_open,
            "high": rounded_high,
            "low": rounded_low,
            "close": rounded_close,
            "volume": volumes,
        }
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False)


def generate_vol_surface(output_path: Path, spot: float = 75.0, seed: int = 42) -> None:
    """Generate a parametric implied volatility surface with skew and term structure."""
    rng = np.random.default_rng(seed)
    expiries = [14, 30, 60, 90, 120, 180, 270, 365]
    moneyness_grid = np.linspace(0.75, 1.25, 15)

    rows: list[dict[str, float | int]] = []
    for days in expiries:
        tau = days / 365.0
        atm_vol = 0.22 + 0.06 * np.exp(-2.8 * tau)
        skew = -0.18 / np.sqrt(tau + 0.08)
        curvature = 0.42 / np.sqrt(tau + 0.12)

        for moneyness in moneyness_grid:
            log_m = float(np.log(moneyness))
            iv = atm_vol + skew * log_m * 0.25 + curvature * (log_m**2)
            iv += float(rng.normal(0.0, 0.0025))
            iv = float(np.clip(iv, 0.10, 0.85))
            rows.append(
                {
                    "expiry_days": int(days),
                    "strike": round(spot * float(moneyness), 2),
                    "moneyness": round(float(moneyness), 4),
                    "implied_vol": round(iv * 100.0, 2),
                }
            )

    df = pd.DataFrame(rows)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False)


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    data_dir = root / "data"
    generate_vod_timeseries(data_dir / "vod_l_timeseries.csv")
    generate_vol_surface(data_dir / "vol_surface.csv")
    print(f"Generated datasets in {data_dir}")


if __name__ == "__main__":
    main()
