"""Unit tests for startup CSV ingestion, analytics, and the insight agent."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from app.analytics import compute_metrics, enrich_timeseries, pivot_vol_surface
from app.data_loader import (
    DataValidationError,
    load_timeseries_csv,
    load_vol_surface_csv,
)
from app.insights import MarketInsightAgent


@pytest.fixture()
def sample_timeseries_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=6, freq="B"),
            "open": [100.0, 102.0, 104.0, 101.0, 96.0, 110.0],
            "high": [103.0, 105.0, 106.0, 102.0, 99.0, 112.0],
            "low": [99.0, 101.0, 100.0, 95.0, 94.0, 108.0],
            "close": [100.0, 104.0, 102.0, 96.0, 98.0, 110.0],
            "volume": [1000, 1200, 1100, 1500, 1300, 1400],
        }
    )


def test_load_timeseries_csv_valid(tmp_path: Path, sample_timeseries_df: pd.DataFrame) -> None:
    csv_file = tmp_path / "vod.csv"
    sample_timeseries_df.to_csv(csv_file, index=False)

    loaded = load_timeseries_csv(csv_file)
    assert len(loaded) == 6
    assert pd.api.types.is_datetime64_any_dtype(loaded["date"])


def test_load_timeseries_csv_missing_column_raises(tmp_path: Path) -> None:
    csv_file = tmp_path / "bad.csv"
    pd.DataFrame({"date": ["2026-01-01"], "close": [75.0]}).to_csv(csv_file, index=False)

    with pytest.raises(DataValidationError, match="missing required columns"):
        load_timeseries_csv(csv_file)


def test_load_timeseries_rejects_missing_numeric(tmp_path: Path) -> None:
    csv_file = tmp_path / "missing.csv"
    pd.DataFrame(
        {
            "date": ["2026-01-01"],
            "open": [100.0],
            "high": [101.0],
            "low": [99.0],
            "close": [100.0],
            "volume": [None],
        }
    ).to_csv(csv_file, index=False)

    with pytest.raises(DataValidationError, match="missing date or numeric"):
        load_timeseries_csv(csv_file)


def test_load_timeseries_rejects_inverted_high(tmp_path: Path) -> None:
    csv_file = tmp_path / "inverted.csv"
    pd.DataFrame(
        {
            "date": ["2026-01-01"],
            "open": [100.0],
            "high": [99.0],
            "low": [98.0],
            "close": [100.0],
            "volume": [1000],
        }
    ).to_csv(csv_file, index=False)

    with pytest.raises(DataValidationError, match="high is below"):
        load_timeseries_csv(csv_file)


def test_load_vol_surface_csv_and_pivot(tmp_path: Path) -> None:
    csv_file = tmp_path / "vol.csv"
    pd.DataFrame(
        {
            "expiry_days": [30, 30, 90, 90],
            "strike": [70.0, 80.0, 70.0, 80.0],
            "moneyness": [0.9, 1.1, 0.9, 1.1],
            "implied_vol": [28.5, 24.0, 26.0, 22.5],
        }
    ).to_csv(csv_file, index=False)

    loaded = load_vol_surface_csv(csv_file)
    matrix = pivot_vol_surface(loaded)
    assert matrix.shape == (2, 2)
    assert matrix.loc[30, 0.9] == pytest.approx(28.5)


def test_load_vol_surface_rejects_missing_implied_vol(tmp_path: Path) -> None:
    csv_file = tmp_path / "missing-vol.csv"
    pd.DataFrame(
        {
            "expiry_days": [30],
            "strike": [75.0],
            "moneyness": [1.0],
            "implied_vol": [None],
        }
    ).to_csv(csv_file, index=False)

    with pytest.raises(DataValidationError, match="missing numeric"):
        load_vol_surface_csv(csv_file)


def test_load_vol_surface_rejects_duplicate_grid(tmp_path: Path) -> None:
    csv_file = tmp_path / "dup.csv"
    pd.DataFrame(
        {
            "expiry_days": [30, 30],
            "strike": [70.0, 70.0],
            "moneyness": [1.0, 1.0],
            "implied_vol": [20.0, 21.0],
        }
    ).to_csv(csv_file, index=False)

    with pytest.raises(DataValidationError, match="duplicate"):
        load_vol_surface_csv(csv_file)


def test_enrich_timeseries_adds_expected_columns(sample_timeseries_df: pd.DataFrame) -> None:
    enriched = enrich_timeseries(sample_timeseries_df, short_window=3, long_window=4)
    expected = {"sma_short", "ema_long", "bb_upper", "bb_lower", "rolling_vol_pct", "drawdown_pct"}
    assert expected.issubset(set(enriched.columns))
    assert (enriched["bb_upper"] >= enriched["bb_lower"]).all()


def test_compute_metrics_return_and_drawdown(sample_timeseries_df: pd.DataFrame) -> None:
    metrics = compute_metrics(sample_timeseries_df)
    assert metrics.last_close == 110.0
    assert metrics.period_return_pct == pytest.approx(10.0)
    assert metrics.max_drawdown_pct == pytest.approx(-7.69, abs=0.02)
    assert metrics.avg_daily_volume == 1250.0


def test_insight_agent_uses_the_requested_windows() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=5, freq="B"),
            "open": [20.0, 20.0, 20.0, 10.0, 12.0],
            "high": [21.0, 21.0, 21.0, 11.0, 13.0],
            "low": [19.0, 19.0, 19.0, 9.0, 11.0],
            "close": [20.0, 20.0, 20.0, 10.0, 12.0],
            "volume": [1000, 1000, 1000, 1000, 1000],
        }
    )
    agent = MarketInsightAgent()
    short = agent.timeseries_brief(frame, short_window=2, long_window=2)
    long = agent.timeseries_brief(frame, short_window=5, long_window=5)
    assert short.observations[0] != long.observations[0]


def test_insight_agent_describes_up_move(sample_timeseries_df: pd.DataFrame) -> None:
    brief = MarketInsightAgent().timeseries_brief(sample_timeseries_df)
    assert "110.00p" in brief.summary
    assert "+10.00%" in brief.summary
    assert brief.source == "local-analyst-agent"
    assert any("drawdown" in item.lower() for item in brief.observations)


def test_insight_agent_reads_surface_skew() -> None:
    surface = pd.DataFrame(
        {
            "expiry_days": [14, 14, 14, 365, 365, 365],
            "strike": [60.0, 75.0, 90.0, 60.0, 75.0, 90.0],
            "moneyness": [0.8, 1.0, 1.2, 0.8, 1.0, 1.2],
            "implied_vol": [32.0, 24.0, 20.0, 22.0, 20.0, 19.0],
        }
    )
    brief = MarketInsightAgent().surface_brief(surface)
    assert "Front-end" in brief.summary or "front-end" in brief.summary
    assert any("put skew" in item.lower() for item in brief.observations)


def test_committed_datasets_load_cleanly() -> None:
    ts_path = Path("data/vod_l_timeseries.csv")
    vs_path = Path("data/vol_surface.csv")
    ts_df = load_timeseries_csv(ts_path)
    vs_df = load_vol_surface_csv(vs_path)
    assert len(ts_df) >= 100
    assert len(vs_df) >= 20
    brief = MarketInsightAgent().timeseries_brief(ts_df)
    assert brief.source == "local-analyst-agent"
