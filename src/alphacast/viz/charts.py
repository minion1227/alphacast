"""Plotly figures shared by the static HTML report and the Streamlit dashboard.

Palette: validated reference categorical order (blue, orange, aqua, yellow,
magenta, ...), blue<->red diverging pair with a gray midpoint, one-hue
sequential. Rules followed: one y-axis per chart, thin marks, recessive grid,
direct labels only where they matter, hover on every chart.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
BLUE, RED, GRAY = "#257de0", "#ec4647", "#9c9c9c"
BAND80, BAND95 = "rgba(37,125,224,0.28)", "rgba(37,125,224,0.12)"
TEXT, TEXT2, GRID, SURFACE = "#191919", "#666666", "#ececec", "#ffffff"


def _layout(fig: go.Figure, title: str, height: int = 380, **kw) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, x=0, xanchor="left", xref="paper", font=dict(size=15, color=TEXT)),
        height=height, paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family="Inter, Segoe UI, system-ui, sans-serif", size=12, color=TEXT2),
        margin=dict(l=60, r=30, t=50, b=40), hovermode="x unified", showlegend=False, **kw,
    )
    fig.update_xaxes(showgrid=False, linecolor=GRID, ticks="outside", tickcolor=GRID)
    fig.update_yaxes(gridcolor=GRID, gridwidth=1, zeroline=False, linecolor=GRID)
    return fig


def price_history(daily: pd.DataFrame, regimes: list[dict]) -> go.Figure:
    fig = go.Figure(go.Scatter(x=daily["date"], y=daily["close"], mode="lines", line=dict(color=BLUE, width=2),
                               name="Close", hovertemplate="%{y:.5f} TAO<extra></extra>"))
    for r in regimes:
        x = pd.Timestamp(r["date"], tz="UTC")
        if x < daily["date"].min():
            continue
        fig.add_vline(x=x, line=dict(color=GRAY, width=1))
        fig.add_annotation(x=x, y=1, yref="paper", text=r.get("short", r["key"]), showarrow=False,
                           textangle=-90, xanchor="right", yanchor="top", font=dict(size=10, color=TEXT2))
    ticks = [0.002, 0.003, 0.004, 0.006, 0.008, 0.012, 0.016, 0.024]
    fig.update_yaxes(type="log", title="TAO per alpha (log scale)", tickvals=ticks, ticktext=[f"{t:g}" for t in ticks])
    return _layout(fig, "Alpha price with protocol regime changes", 420)


def net_flow(daily: pd.DataFrame) -> go.Figure:
    d = daily.dropna(subset=["net_tao_flow"])
    colors = np.where(d["net_tao_flow"] >= 0, BLUE, RED)
    fig = go.Figure(go.Bar(x=d["date"], y=d["net_tao_flow"], marker=dict(color=colors, line_width=0),
                           hovertemplate="%{y:+,.0f} TAO<extra>net flow</extra>"))
    fig.add_hline(y=0, line=dict(color=GRAY, width=1))
    fig.update_yaxes(title="TAO / day (excl. emission)")
    return _layout(fig, "Net TAO flow into the pool: blue = net staking, red = net unstaking", 320, bargap=0.15)


def forecast_fan(daily: pd.DataFrame, fc: pd.DataFrame, lookback: int = 45) -> go.Figure:
    hist = daily.tail(lookback)
    f = fc.sort_values("horizon")
    x0 = pd.Timestamp(f["asof_date"].iloc[0])
    x0 = x0.tz_localize("UTC") if x0.tzinfo is None else x0
    xs = [x0] + [x0 + pd.Timedelta(days=int(h)) for h in f["horizon"]]
    c0 = float(f["last_close"].iloc[0])
    fig = go.Figure()
    for lo, hi, color, name in [("lo95", "hi95", BAND95, "95% interval"), ("lo80", "hi80", BAND80, "80% interval")]:
        fig.add_trace(go.Scatter(x=xs + xs[::-1], y=[c0, *f[hi]] + [*f[lo]][::-1] + [c0], fill="toself", mode="lines",
                                 fillcolor=color, line=dict(width=0), hoverinfo="skip", name=name))
    fig.add_trace(go.Scatter(x=hist["date"], y=hist["close"], mode="lines", line=dict(color=BLUE, width=2),
                             name="Actual", hovertemplate="%{y:.5f}<extra>actual</extra>"))
    fig.add_trace(go.Scatter(x=xs, y=[c0, *f["pred_price"]], mode="lines+markers",
                             line=dict(color=SERIES[1], width=2), marker=dict(size=8, line=dict(color=SURFACE, width=2)),
                             name="Forecast", hovertemplate="%{y:.5f}<extra>forecast</extra>"))
    last = f.iloc[-1]
    fig.add_annotation(x=xs[-1], y=last["pred_price"], text=f"{int(last.horizon)}d: {last.pred_price:.5f}",
                       showarrow=False, xanchor="left", xshift=8, font=dict(color=TEXT, size=11))
    fig.update_yaxes(title="TAO per alpha")
    _layout(fig, "Stacked-ensemble forecast with conformal 80% / 95% intervals", 420)
    fig.update_layout(showlegend=True, margin=dict(t=80),
                      legend=dict(orientation="h", y=1.0, x=1, xanchor="right", yanchor="bottom",
                                  font=dict(color=TEXT2)))
    return fig


def leaderboard(metrics: pd.DataFrame) -> go.Figure:
    reg = metrics[metrics["kind"] == "regressor"]
    hs = sorted(reg["horizon"].unique())
    fig = make_subplots(rows=1, cols=len(hs), shared_yaxes=True, subplot_titles=[f"{h}-day horizon" for h in hs])
    order = reg.groupby("model")["r2_oos_vs_rw"].mean().sort_values().index.tolist()
    for i, h in enumerate(hs, 1):
        g = reg[reg["horizon"] == h].set_index("model").reindex(order)
        colors = [SERIES[1] if m == "stack_nnls" else BLUE for m in g.index]
        fig.add_trace(go.Bar(y=g.index, x=g["r2_oos_vs_rw"], orientation="h", marker=dict(color=colors, line_width=0),
                             customdata=np.c_[g["rmse"], g["directional_accuracy"], g["dm_pvalue_vs_rw"]],
                             hovertemplate="%{y}<br>OOS R² vs RW %{x:+.3f}<br>RMSE %{customdata[0]:.4f}"
                                           "<br>dir. acc %{customdata[1]:.1%}<br>DM p %{customdata[2]:.3f}<extra></extra>"),
                      row=1, col=i)
        fig.add_vline(x=0, line=dict(color=GRAY, width=1), row=1, col=i)
    fig.update_xaxes(title="OOS R² vs random walk (>0 beats it)", tickformat="+.2f")
    _layout(fig, "Walk-forward leaderboard (orange = stacked ensemble)", 430, bargap=0.35)
    fig.update_layout(hovermode="closest")
    return fig


def stack_weights(fc: pd.DataFrame) -> go.Figure:
    rows = [{"horizon": int(r.horizon), "model": m, "weight": w}
            for r in fc.itertuples() for m, w in json.loads(r.stack_weights).items()]
    w = pd.DataFrame(rows)
    hs = sorted(w["horizon"].unique())
    fig = make_subplots(rows=1, cols=len(hs), shared_yaxes=True, subplot_titles=[f"{h}-day" for h in hs])
    order = w.groupby("model")["weight"].mean().sort_values().index.tolist()
    for i, h in enumerate(hs, 1):
        g = w[w["horizon"] == h].set_index("model").reindex(order)
        fig.add_trace(go.Bar(y=g.index, x=g["weight"], orientation="h", marker=dict(color=BLUE, line_width=0),
                             hovertemplate="%{y}: %{x:.3f}<extra></extra>"), row=1, col=i)
        fig.update_xaxes(range=[0, max(0.05, float(g["weight"].max()) * 1.15)], row=1, col=i)
        if g["weight"].sum() == 0:
            fig.add_annotation(text="all weights 0:<br>forecast = random walk", showarrow=False,
                               xref=f"x{i if i > 1 else ''} domain", yref=f"y{i if i > 1 else ''} domain",
                               x=0.5, y=0.5, font=dict(color=TEXT2, size=12))
    fig.update_xaxes(title="NNLS weight")
    _layout(fig, "Stack weights (sum < 1 = shrinkage toward the random walk)", 360, bargap=0.35)
    fig.update_layout(hovermode="closest")
    return fig


def feature_importance(imp: pd.DataFrame, horizon: int, top: int = 15) -> go.Figure:
    g = imp[imp["horizon"] == horizon].nlargest(top, "gain").iloc[::-1]
    fig = go.Figure(go.Bar(y=g["feature"], x=g["gain"], orientation="h", marker=dict(color=BLUE, line_width=0),
                           hovertemplate="%{y}: %{x:.4f}<extra></extra>"))
    fig.update_xaxes(title="XGBoost gain")
    _layout(fig, f"Top {top} features ({horizon}-day XGBoost)", 440, bargap=0.3)
    fig.update_layout(hovermode="closest")
    return fig


def selling(summary: dict) -> go.Figure:
    s = pd.Series(summary["vs_sell_daily_pct"]).drop("sell_daily")
    colors = np.where(s >= 0, BLUE, RED)
    fig = go.Figure(go.Bar(y=s.index, x=s.values, orientation="h", marker=dict(color=colors, line_width=0),
                           text=[f"{v:+.1f}%" for v in s.values], textposition="outside",
                           textfont=dict(color=TEXT), hovertemplate="%{y}: %{x:+.2f}%<extra></extra>"))
    fig.add_vline(x=0, line=dict(color=GRAY, width=1))
    fig.update_xaxes(title="TAO received vs selling every day (%)")
    _layout(fig, f"Miner sell-timing backtest ({summary['period'][0]} to {summary['period'][1]})", 320, bargap=0.4)
    fig.update_layout(hovermode="closest")
    return fig


def rank_gate(daily: pd.DataFrame) -> go.Figure | None:
    if "net_rank" not in daily or daily["net_rank"].isna().all():
        return None
    d = daily.dropna(subset=["net_rank"])
    fig = go.Figure(go.Scatter(x=d["date"], y=d["net_rank"], mode="lines", line=dict(color=BLUE, width=2),
                               hovertemplate="rank #%{y:.0f}<extra></extra>"))
    fig.add_hline(y=32, line=dict(color=GRAY, width=1), annotation_text="emission-gate bar: rank 32 (live from 2026-07-27)",
                  annotation_position="top left", annotation_font=dict(color=TEXT2, size=11))
    fig.update_yaxes(autorange="reversed", title="rank by moving-price share")
    return _layout(fig, "Emission-share rank among all subnets (lower is better)", 320)


# ------------------------------------------------------------- distribution forecasts
BAND50 = "rgba(37,125,224,0.45)"
# fixed colour per model (colour follows the entity, never its rank)
PROB_MODELS = ["combo_crps", "combo_recal", "garch_fhs", "chronos3_mini", "chronos3_mini_cov", "chronos3_small",
               "lgbm_quantile", "qr_har"]
PROB_LABELS = {"combo_crps": "Combined (headline)", "combo_recal": "Combined + recalibrated (rejected)", "garch_fhs": "GJR-GARCH FHS",
               "chronos3_mini": "Chronos-3 mini", "chronos3_mini_cov": "Chronos-3 mini + flows",
               "chronos3_small": "Chronos-3 small", "lgbm_quantile": "LightGBM quantile",
               "qr_har": "Quantile regression", "rw_historical": "Random walk (baseline)"}


def _prob_color(model: str) -> str:
    return SERIES[PROB_MODELS.index(model)] if model in PROB_MODELS else GRAY


def distribution_fan(daily: pd.DataFrame, pfc: pd.DataFrame, lookback: int = 60) -> go.Figure:
    """Daily path forecast: median with 50% / 80% / 95% bands, plus recent history."""
    f = pfc[pfc["freq"] == "1d"].sort_values("horizon")
    hist = daily.tail(lookback)
    x0 = pd.Timestamp(f["asof"].iloc[0])
    xs = [x0, *pd.to_datetime(f["target_time"])]
    c0 = float(f["last_close"].iloc[0])
    fig = go.Figure()
    for lo, hi, color, name in [("q025", "q975", BAND95, "95% range"), ("q100", "q900", BAND80, "80% range"),
                                ("q250", "q750", BAND50, "50% range")]:
        fig.add_trace(go.Scatter(x=xs + xs[::-1], y=[c0, *f[hi]] + [*f[lo]][::-1] + [c0], fill="toself",
                                 mode="lines", fillcolor=color, line=dict(width=0), hoverinfo="skip", name=name))
    fig.add_trace(go.Scatter(x=hist["date"], y=hist["close"], mode="lines", line=dict(color=BLUE, width=2),
                             name="Actual", hovertemplate="%{y:.6f}<extra>actual</extra>"))
    cd = np.c_[f["q100"], f["q900"], f["q025"], f["q975"], f["prob_up"]]
    fig.add_trace(go.Scatter(x=xs, y=[c0, *f["median_price"]], mode="lines+markers",
                             line=dict(color=SERIES[1], width=2), marker=dict(size=8, line=dict(color=SURFACE, width=2)),
                             customdata=np.vstack([[c0, c0, c0, c0, np.nan], cd]), name="Median",
                             hovertemplate="median %{y:.6f}<br>80%: %{customdata[0]:.6f} – %{customdata[1]:.6f}"
                                           "<br>95%: %{customdata[2]:.6f} – %{customdata[3]:.6f}"
                                           "<br>P(up) %{customdata[4]:.0%}<extra></extra>"))
    last = f.iloc[-1]
    for col, label in [("q900", "90th pct"), ("median_price", "median"), ("q100", "10th pct")]:
        fig.add_annotation(x=xs[-1], y=last[col], text=f"{label} {last[col]:.5f}", showarrow=False, xanchor="left",
                           xshift=8, font=dict(color=TEXT, size=11))
    fig.update_yaxes(title="TAO per alpha")
    fig.update_xaxes(range=[hist["date"].iloc[0], xs[-1] + pd.Timedelta(days=4)])
    _layout(fig, "7-day distribution forecast (CRPS-weighted model combination)", 440)
    fig.update_layout(showlegend=True, margin=dict(t=80, r=110),
                      legend=dict(orientation="h", y=1.0, x=1, xanchor="right", yanchor="bottom",
                                  font=dict(color=TEXT2)))
    return fig


def crps_skill(metrics: pd.DataFrame, freq: str = "1d") -> go.Figure:
    """CRPS skill vs the random-walk baseline by horizon, one line per model."""
    m = metrics[(metrics["freq"] == freq) & (metrics["model"] != "rw_historical")]
    unit = "day" if freq == "1d" else "×4h bar"
    fig = go.Figure()
    fig.add_hline(y=0, line=dict(color=GRAY, width=1, dash="dot"))
    for model in [x for x in PROB_MODELS if x in set(m["model"])]:
        g = m[m["model"] == model].sort_values("horizon")
        bold = model == "combo_crps"
        fig.add_trace(go.Scatter(
            x=g["horizon"], y=g["crps_skill_vs_rw"] * 100, mode="lines+markers", name=PROB_LABELS.get(model, model),
            line=dict(color=_prob_color(model), width=3 if bold else 2),
            marker=dict(size=8, line=dict(color=SURFACE, width=2)),
            customdata=np.c_[g["dm_pvalue_crps"], g["coverage80"], g["width80_pct"]],
            hovertemplate="%{fullData.name}<br>skill %{y:+.1f}%<br>DM p %{customdata[0]:.3f}"
                          "<br>80% coverage %{customdata[1]:.0%} · width %{customdata[2]:.1f}%<extra></extra>"))
    fig.update_xaxes(title=f"horizon ({unit}s ahead)", dtick=1)
    fig.update_yaxes(title="CRPS skill vs random walk (%)", ticksuffix="%")
    _layout(fig, f"Distribution accuracy by horizon ({freq}) - above 0 beats the random walk", 420)
    fig.update_layout(showlegend=True, hovermode="closest",
                      legend=dict(orientation="v", x=1.02, y=1, font=dict(color=TEXT2)), margin=dict(r=200))
    return fig


def calibration(calib: pd.DataFrame, freq: str, horizon: int,
                models=("combo_crps", "rw_historical")) -> go.Figure:
    """Reliability diagram: share of outcomes below each forecast quantile vs its nominal level."""
    c = calib[(calib["freq"] == freq) & (calib["horizon"] == horizon)]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=GRAY, width=1, dash="dot"),
                             name="perfect", hoverinfo="skip"))
    for model in models:
        g = c[c["model"] == model]
        if g.empty:
            continue
        fig.add_trace(go.Scatter(x=g["level"], y=g["observed"], mode="lines+markers",
                                 name=PROB_LABELS.get(model, model), line=dict(color=_prob_color(model), width=2),
                                 marker=dict(size=8, line=dict(color=SURFACE, width=2)),
                                 hovertemplate="nominal %{x:.3f}<br>observed %{y:.3f}<extra>%{fullData.name}</extra>"))
    fig.update_xaxes(title="forecast quantile level", range=[0, 1])
    fig.update_yaxes(title="observed share below", range=[0, 1])
    unit = "d" if freq == "1d" else "×4h"
    _layout(fig, f"Calibration, {horizon}{unit} horizon (on the diagonal = honest probabilities)", 400)
    fig.update_layout(showlegend=True, hovermode="closest",
                      legend=dict(orientation="h", y=1.0, x=1, xanchor="right", yanchor="bottom",
                                  font=dict(color=TEXT2)), margin=dict(t=80))
    return fig
