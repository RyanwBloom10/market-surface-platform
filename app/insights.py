"""Local market insight agent.

The agent turns validated CSV analytics into a short brief the UI and CI can
both show. It does not call a hosted model unless INSIGHT_LLM_API_KEY and
INSIGHT_LLM_BASE_URL are set. Without those, the deterministic brief is the
result, so startup and GitHub Actions stay offline.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

import pandas as pd

from app.analytics import compute_metrics, enrich_timeseries


@dataclass(frozen=True)
class MarketBrief:
    title: str
    summary: str
    observations: tuple[str, ...]
    source: str

    def render(self) -> str:
        lines = [self.summary, ""]
        lines.extend(f"- {item}" for item in self.observations)
        lines.extend(["", f"Source: {self.source}"])
        return "\n".join(lines)


class MarketInsightAgent:
    """Rule-based analyst over OHLCV bars and an implied-vol grid."""

    source_name = "local-analyst-agent"

    def timeseries_brief(
        self,
        ohlcv: pd.DataFrame,
        short_window: int = 20,
        long_window: int = 50,
    ) -> MarketBrief:
        if ohlcv.empty:
            return MarketBrief(
                title="VOD.L session brief",
                summary="No rows in the selected window.",
                observations=("Widen the date range to generate a brief.",),
                source=self.source_name,
            )

        metrics = compute_metrics(ohlcv)
        enriched = enrich_timeseries(ohlcv, short_window=short_window, long_window=long_window)
        last = enriched.iloc[-1]
        last_close = float(last["close"])
        sma = float(last["sma_short"])
        ema = float(last["ema_long"])

        if metrics.period_return_pct > 5:
            trend = "the window is higher"
        elif metrics.period_return_pct < -5:
            trend = "the window is lower"
        else:
            trend = "the window is range-bound"

        if last_close > sma and last_close > ema:
            trend_vs_averages = "Last price is above both the short SMA and the long EMA."
        elif last_close < sma and last_close < ema:
            trend_vs_averages = "Last price is below both the short SMA and the long EMA."
        else:
            trend_vs_averages = "Last price is mixed versus the short SMA and the long EMA."

        if metrics.annualized_vol_pct >= 30:
            vol_regime = "Volatility is elevated for this sample."
        elif metrics.annualized_vol_pct <= 15:
            vol_regime = "Volatility is subdued for this sample."
        else:
            vol_regime = "Volatility is in a mid range for this sample."

        if metrics.max_drawdown_pct <= -15:
            dd_note = "The drawdown is deep enough to dominate the window."
        else:
            dd_note = "The drawdown stays inside a moderate band for the window."

        summary = (
            f"VOD.L last printed {metrics.last_close:.2f}p and {trend} "
            f"({metrics.period_return_pct:+.2f}% over the selected bars)."
        )
        observations = (
            trend_vs_averages,
            f"{vol_regime} Annualized vol is {metrics.annualized_vol_pct:.2f}%.",
            f"{dd_note} Max drawdown is {metrics.max_drawdown_pct:.2f}%.",
            f"Average daily volume is {metrics.avg_daily_volume:,.0f} shares.",
        )
        return self._maybe_enrich(
            MarketBrief(
                title="VOD.L session brief",
                summary=summary,
                observations=observations,
                source=self.source_name,
            )
        )

    def surface_brief(self, surface: pd.DataFrame) -> MarketBrief:
        if surface.empty:
            return MarketBrief(
                title="Volatility surface brief",
                summary="The implied volatility grid is empty.",
                observations=("Check vol_surface.csv.",),
                source=self.source_name,
            )

        expiries = sorted(int(value) for value in surface["expiry_days"].unique())
        front = expiries[0]
        back = expiries[-1]
        front_atm = _atm_vol(surface, front)
        back_atm = _atm_vol(surface, back)
        front_skew = _skew(surface, front)

        if front_atm > back_atm + 1.0:
            term = (
                f"Front-end ATM vol ({front_atm:.1f}% at {front}d) sits above "
                f"the long end ({back_atm:.1f}% at {back}d)."
            )
        elif back_atm > front_atm + 1.0:
            term = (
                f"The long end ({back_atm:.1f}% at {back}d) sits above "
                f"front-end ATM vol ({front_atm:.1f}% at {front}d)."
            )
        else:
            term = (
                f"ATM vol is nearly flat from {front}d ({front_atm:.1f}%) "
                f"to {back}d ({back_atm:.1f}%)."
            )

        if front_skew > 1.0:
            skew_note = (
                f"The {front}d smile has put skew: low-strike vol is "
                f"{front_skew:.1f} vol points above high-strike vol."
            )
        elif front_skew < -1.0:
            skew_note = (
                f"The {front}d smile is inverted: high-strike vol is "
                f"{abs(front_skew):.1f} vol points above low-strike vol."
            )
        else:
            skew_note = f"The {front}d smile is roughly symmetric around spot."

        return self._maybe_enrich(
            MarketBrief(
                title="Volatility surface brief",
                summary=term,
                observations=(
                    skew_note,
                    f"Grid covers {len(expiries)} expiries and {len(surface)} points.",
                    "Figures are read from the startup CSV. They are not a live quote.",
                ),
                source=self.source_name,
            )
        )

    def _maybe_enrich(self, brief: MarketBrief) -> MarketBrief:
        """Optionally rewrite the brief with an OpenAI-compatible chat API."""
        api_key = os.getenv("INSIGHT_LLM_API_KEY", "").strip()
        base_url = os.getenv("INSIGHT_LLM_BASE_URL", "").strip().rstrip("/")
        model = os.getenv("INSIGHT_LLM_MODEL", "gpt-4o-mini").strip()
        if not api_key or not base_url:
            return brief

        payload = {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a markets assistant. Rewrite the brief in 4 short "
                        "sentences. Do not invent prices or vols that are not provided."
                    ),
                },
                {"role": "user", "content": brief.render()},
            ],
        }
        endpoint = f"{base_url}/chat/completions"
        if not endpoint.startswith(("https://", "http://")):
            raise ValueError("Insight model URL must be http or https")
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=8) as response:  # nosec B310
                body = json.loads(response.read().decode())
            text = body["choices"][0]["message"]["content"].strip()
        except (urllib.error.URLError, KeyError, TimeoutError, json.JSONDecodeError) as exc:
            return MarketBrief(
                title=brief.title,
                summary=brief.summary,
                observations=brief.observations + (f"External model call failed: {exc}",),
                source=self.source_name,
            )
        return MarketBrief(
            title=brief.title,
            summary=text,
            observations=brief.observations,
            source=f"external-llm:{model}",
        )


def _atm_vol(surface: pd.DataFrame, expiry_days: int) -> float:
    subset = surface[surface["expiry_days"] == expiry_days]
    idx = (subset["moneyness"] - 1.0).abs().idxmin()
    return float(subset.loc[idx, "implied_vol"])


def _skew(surface: pd.DataFrame, expiry_days: int) -> float:
    subset = surface[surface["expiry_days"] == expiry_days]
    low = subset.loc[subset["moneyness"].idxmin()]
    high = subset.loc[subset["moneyness"].idxmax()]
    return float(low["implied_vol"] - high["implied_vol"])


def main() -> None:
    from app.data_loader import load_all_datasets

    bundle = load_all_datasets()
    agent = MarketInsightAgent()
    timeseries_brief = agent.timeseries_brief(bundle.timeseries)
    surface_brief = agent.surface_brief(bundle.vol_surface)

    print("=== Local market insight agent ===")
    print(timeseries_brief.render())
    print()
    print(surface_brief.render())
    if os.getenv("INSIGHT_LLM_API_KEY"):
        print("External LLM enrichment is configured.")
    else:
        print(
            "External LLM not configured (INSIGHT_LLM_API_KEY unset). "
            "Local agent output is authoritative."
        )


if __name__ == "__main__":
    main()
