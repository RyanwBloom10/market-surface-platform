"""Streamlit entrypoint for Market Surface Platform."""

from __future__ import annotations

import os
import platform
import socket
import sys
from pathlib import Path

# `streamlit run app/main.py` puts app/ on sys.path, not the repo root.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import streamlit as st  # noqa: E402
from plotly.subplots import make_subplots  # noqa: E402

from app.analytics import compute_metrics, enrich_timeseries, pivot_vol_surface  # noqa: E402
from app.data_loader import DatasetBundle, load_all_datasets  # noqa: E402
from app.insights import MarketInsightAgent  # noqa: E402

st.set_page_config(
    page_title="Market Surface Platform",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource(show_spinner="Loading startup CSV datasets...")
def get_startup_data() -> DatasetBundle:
    """Read and validate CSV files once at application startup."""
    return load_all_datasets()


def _filter_window(df: pd.DataFrame, date_range: object) -> pd.DataFrame:
    if isinstance(date_range, tuple) and len(date_range) == 2:
        start_d, end_d = date_range
        if start_d is None or end_d is None:
            return df.iloc[0:0].copy()
        mask = (df["date"].dt.date >= start_d) & (df["date"].dt.date <= end_d)
        return df.loc[mask].copy()
    return df.copy()


def _show_brief(title: str, body: str) -> None:
    with st.container(border=True):
        st.markdown(f"**{title}**")
        st.markdown(body)


def render_timeseries_tab(bundle: DatasetBundle, agent: MarketInsightAgent) -> None:
    df = bundle.timeseries

    with st.sidebar:
        st.header("Timeseries Controls")
        min_date = df["date"].min().date()
        max_date = df["date"].max().date()
        date_range = st.date_input(
            "Date Range",
            value=(min_date, max_date),
            min_value=min_date,
            max_value=max_date,
        )
        short_win = st.slider("Short SMA Window (days)", 5, 50, 20)
        long_win = st.slider("Long EMA Window (days)", 20, 150, 50)
        show_bb = st.checkbox("Show Bollinger Bands (20, 2σ)", value=True)
        chart_type = st.radio("Price Series Style", ["Candlestick", "Line"], horizontal=True)

    filtered = _filter_window(df, date_range)
    if filtered.empty:
        st.warning("The selected date range has no rows.")
        return

    enriched = enrich_timeseries(filtered, short_window=short_win, long_window=long_win)
    metrics = compute_metrics(filtered)
    brief = agent.timeseries_brief(filtered, short_window=short_win, long_window=long_win)

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Last Close (VOD.L)", f"{metrics.last_close:.2f}p")
    c2.metric("Period Return", f"{metrics.period_return_pct:+.2f}%")
    c3.metric("Annualized Vol", f"{metrics.annualized_vol_pct:.2f}%")
    c4.metric("Max Drawdown", f"{metrics.max_drawdown_pct:.2f}%")
    c5.metric("Avg Daily Volume", f"{metrics.avg_daily_volume / 1e6:.2f}M")
    _show_brief(brief.title, brief.render())

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.05,
        row_heights=[0.74, 0.26],
        subplot_titles=("VOD.L Price Action & Technical Overlays", "Daily Volume"),
    )

    if chart_type == "Candlestick":
        fig.add_trace(
            go.Candlestick(
                x=enriched["date"],
                open=enriched["open"],
                high=enriched["high"],
                low=enriched["low"],
                close=enriched["close"],
                name="VOD.L OHLC",
            ),
            row=1,
            col=1,
        )
    else:
        fig.add_trace(
            go.Scatter(
                x=enriched["date"],
                y=enriched["close"],
                mode="lines",
                name="Close",
                line={"width": 2, "color": "#2dd4bf"},
            ),
            row=1,
            col=1,
        )

    fig.add_trace(
        go.Scatter(
            x=enriched["date"],
            y=enriched["sma_short"],
            mode="lines",
            name=f"SMA {short_win}",
            line={"width": 1.6, "color": "#f59e0b"},
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=enriched["date"],
            y=enriched["ema_long"],
            mode="lines",
            name=f"EMA {long_win}",
            line={"width": 1.6, "color": "#60a5fa"},
        ),
        row=1,
        col=1,
    )

    if show_bb:
        fig.add_trace(
            go.Scatter(
                x=enriched["date"],
                y=enriched["bb_upper"],
                mode="lines",
                name="BB Upper",
                line={"width": 1, "dash": "dot", "color": "rgba(148,163,184,0.7)"},
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=enriched["date"],
                y=enriched["bb_lower"],
                mode="lines",
                name="BB Lower",
                fill="tonexty",
                fillcolor="rgba(148,163,184,0.12)",
                line={"width": 1, "dash": "dot", "color": "rgba(148,163,184,0.7)"},
            ),
            row=1,
            col=1,
        )

    fig.add_trace(
        go.Bar(
            x=enriched["date"],
            y=enriched["volume"],
            name="Volume",
            marker_color="rgba(96,165,250,0.45)",
        ),
        row=2,
        col=1,
    )

    fig.update_layout(
        height=640,
        xaxis_rangeslider_visible=False,
        template="plotly_dark",
        margin={"l": 20, "r": 20, "t": 40, "b": 20},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1},
    )
    st.plotly_chart(fig, use_container_width=True)

    col_left, col_right = st.columns(2)
    with col_left:
        vol_fig = go.Figure(
            go.Scatter(
                x=enriched["date"],
                y=enriched["rolling_vol_pct"],
                mode="lines",
                name="20D Rolling Vol (%)",
                line={"color": "#c084fc", "width": 2},
            )
        )
        vol_fig.update_layout(
            title="20-Day Rolling Annualized Volatility (%)",
            height=300,
            template="plotly_dark",
            margin={"l": 20, "r": 20, "t": 40, "b": 20},
        )
        st.plotly_chart(vol_fig, use_container_width=True)

    with col_right:
        dd_fig = go.Figure(
            go.Scatter(
                x=enriched["date"],
                y=enriched["drawdown_pct"],
                fill="tozeroy",
                mode="lines",
                name="Drawdown (%)",
                line={"color": "#f87171", "width": 1.8},
            )
        )
        dd_fig.update_layout(
            title="Underwater Drawdown Curve (%)",
            height=300,
            template="plotly_dark",
            margin={"l": 20, "r": 20, "t": 40, "b": 20},
        )
        st.plotly_chart(dd_fig, use_container_width=True)


def render_vol_surface_tab(bundle: DatasetBundle, agent: MarketInsightAgent) -> None:
    vs_df = bundle.vol_surface
    matrix = pivot_vol_surface(vs_df)
    brief = agent.surface_brief(vs_df)
    _show_brief(brief.title, brief.render())

    surface_fig = go.Figure(
        data=[
            go.Surface(
                x=matrix.columns.to_numpy(),
                y=matrix.index.to_numpy(),
                z=matrix.to_numpy(),
                colorscale="Viridis",
                colorbar={"title": "IV (%)"},
            )
        ]
    )
    surface_fig.update_layout(
        title="3D Implied Volatility Surface (Moneyness × Time to Expiry)",
        scene={
            "xaxis_title": "Moneyness (K / S)",
            "yaxis_title": "Expiry (Days)",
            "zaxis_title": "Implied Vol (%)",
        },
        height=600,
        template="plotly_dark",
        margin={"l": 10, "r": 10, "t": 45, "b": 10},
    )
    st.plotly_chart(surface_fig, use_container_width=True)

    st.subheader("2D Volatility Smile Slice")
    expiries = sorted(vs_df["expiry_days"].unique().tolist())
    selected_expiries = st.multiselect(
        "Compare Expiry Tenors (Days)",
        options=expiries,
        default=[expiries[0], expiries[len(expiries) // 2], expiries[-1]],
    )

    smile_fig = go.Figure()
    for tenor in selected_expiries:
        subset = vs_df[vs_df["expiry_days"] == tenor]
        smile_fig.add_trace(
            go.Scatter(
                x=subset["moneyness"],
                y=subset["implied_vol"],
                mode="lines+markers",
                name=f"{int(tenor)}D Expiry",
            )
        )
    smile_fig.update_layout(
        xaxis_title="Moneyness (K / S)",
        yaxis_title="Implied Volatility (%)",
        height=360,
        template="plotly_dark",
        margin={"l": 20, "r": 20, "t": 25, "b": 20},
    )
    st.plotly_chart(smile_fig, use_container_width=True)


def render_diagnostics_tab(bundle: DatasetBundle) -> None:
    st.subheader("Startup Ingestion & Kubernetes Runtime Diagnostics")

    col1, col2, col3 = st.columns(3)
    col1.metric("Startup CSV Load Time", f"{bundle.load_ms:.2f} ms")
    col2.metric("Timeseries Rows", f"{len(bundle.timeseries):,}")
    col3.metric("Vol Surface Grid Points", f"{len(bundle.vol_surface):,}")

    runtime_info = {
        "App Version": os.getenv("APP_VERSION", "dev-local"),
        "Environment": os.getenv("APP_ENV", "local"),
        "Pod / Hostname": os.getenv("POD_NAME", socket.gethostname()),
        "Kubernetes Namespace": os.getenv("POD_NAMESPACE", "local-runtime"),
        "Node Name": os.getenv("NODE_NAME", platform.node()),
        "Python Version": platform.python_version(),
        "Insight Agent": "local-analyst-agent (external LLM only if INSIGHT_LLM_API_KEY is set)",
        "Timeseries Source": bundle.timeseries_path,
        "Vol Surface Source": bundle.vol_surface_path,
    }
    st.table({"Runtime Field": list(runtime_info.keys()), "Value": list(runtime_info.values())})

    with st.expander("Preview Startup CSVs"):
        st.caption("VOD.L Timeseries (tail 10 rows)")
        st.dataframe(bundle.timeseries.tail(10), use_container_width=True)
        st.caption("Volatility Surface (head 10 rows)")
        st.dataframe(bundle.vol_surface.head(10), use_container_width=True)


def main() -> None:
    bundle = get_startup_data()
    agent = MarketInsightAgent()

    st.title("Market Surface Platform")
    st.caption(
        "Containerized VOD.L pricing timeseries and 3D implied volatility surface, "
        "loaded from CSV on startup."
    )

    tab_ts, tab_vol, tab_diag = st.tabs(
        ["📈 VOD.L Timeseries", "🌐 3D Volatility Surface", "⚙️ Runtime & Health"]
    )
    with tab_ts:
        render_timeseries_tab(bundle, agent)
    with tab_vol:
        render_vol_surface_tab(bundle, agent)
    with tab_diag:
        render_diagnostics_tab(bundle)


main()
