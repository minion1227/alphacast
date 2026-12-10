"""Plotly figures shared by the static HTML report and the Streamlit dashboard.

Palette: validated reference categorical order (blue, orange, aqua, yellow,
magenta, ...), blue<->red diverging pair with a gray midpoint, one-hue
sequential. Two selected modes: LIGHT (the static report, and the dashboard
in light mode) and DARK, the same hues stepped for each surface. Rules followed: one y-axis
per chart, thin marks, recessive grid, direct labels only where they matter,
hover on every chart.
"""

from __future__ import annotations

import json
from contextvars import ContextVar
from dataclasses import dataclass

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


@dataclass(frozen=True)
class Theme:
    name: str
    series: tuple[str, ...]
    text: str       # primary ink
    text2: str      # secondary ink: ticks, axis titles, legends
    grid: str       # hairline gridlines
    axis: str       # baselines and reference lines
    surface: str    # card colour (marker rings)
    paper: str      # figure background
    hover_bg: str
    font: str

    @property
    def blue(self) -> str:
        return self.series[0]

    @property
    def orange(self) -> str:
        return self.series[1]

    @property
    def red(self) -> str:
        return self.series[7]

    def band(self, alpha: float) -> str:
        h = self.blue.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        return f"rgba({r},{g},{b},{alpha})"


LIGHT = Theme("light", ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"),
              text="#191919", text2="#666666", grid="#ececec", axis="#9c9c9c", surface="#ffffff",
              paper="#ffffff", hover_bg="#ffffff", font="Inter, Segoe UI, system-ui, sans-serif")
DARK = Theme("dark", ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"),
             text="#efefef", text2="#9c9c9c", grid="#303030", axis="#474747", surface="#191919",
             paper="rgba(0,0,0,0)", hover_bg="#262626",
             font='"Source Sans", "Source Sans Pro", system-ui, -apple-system, "Segoe UI", sans-serif')
# The active theme is per context (per thread), not per process: the dashboard
# serves sessions in light and dark mode at the same time, each on its own thread.
_ACTIVE: ContextVar[Theme] = ContextVar("alphacast_chart_theme", default=LIGHT)


def use_theme(theme: Theme | str) -> None:
    """Switch every chart built afterwards (in this context) to ``theme`` ("light" or "dark")."""
    _ACTIVE.set(theme if isinstance(theme, Theme) else {"light": LIGHT, "dark": DARK}[theme])


def theme() -> Theme:
    return _ACTIVE.get()


def _layout(fig: go.Figure, title: str | None, height: int = 380, **kw) -> go.Figure:
    t = theme()
    fig.update_layout(
        title=dict(text=title, x=0, xanchor="left", xref="paper", font=dict(size=15, color=t.text)) if title else None,
        height=height, paper_bgcolor=t.paper, plot_bgcolor=t.paper,
        font=dict(family=t.font, size=12, color=t.text2),
        margin=dict(l=60, r=30, t=50 if title else 20, b=40), hovermode="x unified", showlegend=False,
        hoverlabel=dict(bgcolor=t.hover_bg, bordercolor=t.axis, font=dict(color=t.text, family=t.font)), **kw,
    )
    fig.update_xaxes(showgrid=False, linecolor=t.axis, ticks="outside", tickcolor=t.axis,
                     tickfont=dict(color=t.text2), title_font=dict(color=t.text2))
    fig.update_yaxes(gridcolor=t.grid, gridwidth=1, zeroline=False, linecolor=t.axis, automargin=True,
                     tickfont=dict(color=t.text2), title_font=dict(color=t.text2))
    return fig


def _legend_top(fig: go.Figure, top: int = 80) -> go.Figure:
    fig.update_layout(showlegend=True, margin=dict(t=top),
                      legend=dict(orientation="h", y=1.0, x=1, xanchor="right", yanchor="bottom",
                                  font=dict(color=theme().text2), bgcolor="rgba(0,0,0,0)"))
    return fig


def price_history(daily: pd.DataFrame, regimes: list[dict], title: str | None = "Alpha price with protocol regime changes"
                  ) -> go.Figure:
    t = theme()
    fig = go.Figure(go.Scatter(x=daily["date"], y=daily["close"], mode="lines", line=dict(color=t.blue, width=2),
                               name="Close", hovertemplate="%{y:.5f} TAO<extra></extra>"))
    for r in regimes:
        x = pd.Timestamp(r["date"], tz="UTC")
        if x < daily["date"].min():
            continue
        fig.add_vline(x=x, line=dict(color=t.axis, width=1))
        fig.add_annotation(x=x, y=1, yref="paper", text=r.get("short", r["key"]), showarrow=False,
                           textangle=-90, xanchor="right", yanchor="top", font=dict(size=10, color=t.text2))
    ticks = [0.002, 0.003, 0.004, 0.006, 0.008, 0.012, 0.016, 0.024]
    fig.update_yaxes(type="log", title="TAO per alpha (log scale)", tickvals=ticks, ticktext=[f"{v:g}" for v in ticks])
    return _layout(fig, title, 420)


def net_flow(daily: pd.DataFrame,
             title: str | None = "Net TAO flow into the pool: blue = net staking, red = net unstaking") -> go.Figure:
    t = theme()
    d = daily.dropna(subset=["net_tao_flow"])
    colors = np.where(d["net_tao_flow"] >= 0, t.blue, t.red)
    fig = go.Figure(go.Bar(x=d["date"], y=d["net_tao_flow"], marker=dict(color=colors, line_width=0),
                           hovertemplate="%{y:+,.0f} TAO<extra>net flow</extra>"))
    fig.add_hline(y=0, line=dict(color=t.axis, width=1))
    fig.update_yaxes(title="TAO / day (excl. emission)")
    return _layout(fig, title, 320, bargap=0.15)


def forecast_fan(daily: pd.DataFrame, fc: pd.DataFrame, lookback: int = 45,
                 title: str | None = "Stacked-ensemble forecast with conformal 80% / 95% intervals") -> go.Figure:
    t = theme()
    hist = daily.tail(lookback)
    f = fc.sort_values("horizon")
    x0 = pd.Timestamp(f["asof_date"].iloc[0])
    x0 = x0.tz_localize("UTC") if x0.tzinfo is None else x0
    xs = [x0] + [x0 + pd.Timedelta(days=int(h)) for h in f["horizon"]]
    c0 = float(f["last_close"].iloc[0])
    fig = go.Figure()
    for lo, hi, color, name in [("lo95", "hi95", t.band(0.14), "95% interval"),
                                ("lo80", "hi80", t.band(0.30), "80% interval")]:
        fig.add_trace(go.Scatter(x=xs + xs[::-1], y=[c0, *f[hi]] + [*f[lo]][::-1] + [c0], fill="toself", mode="lines",
                                 fillcolor=color, line=dict(width=0), hoverinfo="skip", name=name))
    fig.add_trace(go.Scatter(x=hist["date"], y=hist["close"], mode="lines", line=dict(color=t.blue, width=2),
                             name="Actual", hovertemplate="%{y:.5f}<extra>actual</extra>"))
    fig.add_trace(go.Scatter(x=xs, y=[c0, *f["pred_price"]], mode="lines+markers",
                             line=dict(color=t.orange, width=2), marker=dict(size=8, line=dict(color=t.surface, width=2)),
                             name="Forecast", hovertemplate="%{y:.5f}<extra>forecast</extra>"))
    last = f.iloc[-1]
    fig.add_annotation(x=xs[-1], y=last["pred_price"], text=f"{int(last.horizon)}d: {last.pred_price:.5f}",
                       showarrow=False, xanchor="left", xshift=8, font=dict(color=t.text, size=11))
    fig.update_yaxes(title="TAO per alpha")
    _layout(fig, title, 420)
    return _legend_top(fig, 80 if title else 40)


def leaderboard(metrics: pd.DataFrame,
                title: str | None = "Walk-forward leaderboard (orange = stacked ensemble)") -> go.Figure:
    t = theme()
    reg = metrics[metrics["kind"] == "regressor"]
    hs = sorted(reg["horizon"].unique())
    fig = make_subplots(rows=1, cols=len(hs), shared_yaxes=True, subplot_titles=[f"{h}-day horizon" for h in hs])
    order = reg.groupby("model")["r2_oos_vs_rw"].mean().sort_values().index.tolist()
    for i, h in enumerate(hs, 1):
        g = reg[reg["horizon"] == h].set_index("model").reindex(order)
        colors = [t.orange if m == "stack_nnls" else t.blue for m in g.index]
        fig.add_trace(go.Bar(y=g.index, x=g["r2_oos_vs_rw"], orientation="h", marker=dict(color=colors, line_width=0),
                             customdata=np.c_[g["rmse"], g["directional_accuracy"], g["dm_pvalue_vs_rw"]],
                             hovertemplate="%{y}<br>OOS R² vs RW %{x:+.3f}<br>RMSE %{customdata[0]:.4f}"
                                           "<br>dir. acc %{customdata[1]:.1%}<br>DM p %{customdata[2]:.3f}<extra></extra>"),
                      row=1, col=i)
        fig.add_vline(x=0, line=dict(color=t.axis, width=1), row=1, col=i)
    fig.update_xaxes(title="OOS R² vs random walk (>0 beats it)", tickformat="+.2f")
    _layout(fig, title, 430, bargap=0.35)
    fig.update_layout(hovermode="closest")
    return fig


def stack_weights(fc: pd.DataFrame,
                  title: str | None = "Stack weights (sum < 1 = shrinkage toward the random walk)") -> go.Figure:
    t = theme()
    rows = [{"horizon": int(r.horizon), "model": m, "weight": w}
            for r in fc.itertuples() for m, w in json.loads(r.stack_weights).items()]
    w = pd.DataFrame(rows)
    hs = sorted(w["horizon"].unique())
    fig = make_subplots(rows=1, cols=len(hs), shared_yaxes=True, subplot_titles=[f"{h}-day" for h in hs])
    order = w.groupby("model")["weight"].mean().sort_values().index.tolist()
    for i, h in enumerate(hs, 1):
        g = w[w["horizon"] == h].set_index("model").reindex(order)
        fig.add_trace(go.Bar(y=g.index, x=g["weight"], orientation="h", marker=dict(color=t.blue, line_width=0),
                             hovertemplate="%{y}: %{x:.3f}<extra></extra>"), row=1, col=i)
        fig.update_xaxes(range=[0, max(0.05, float(g["weight"].max()) * 1.15)], row=1, col=i)
        if g["weight"].sum() == 0:
            fig.add_annotation(text="all weights 0:<br>forecast = random walk", showarrow=False,
                               xref=f"x{i if i > 1 else ''} domain", yref=f"y{i if i > 1 else ''} domain",
                               x=0.5, y=0.5, font=dict(color=t.text2, size=12))
    fig.update_xaxes(title="NNLS weight")
    _layout(fig, title, 360, bargap=0.35)
    fig.update_layout(hovermode="closest")
    return fig


def feature_importance(imp: pd.DataFrame, horizon: int, top: int = 15, title: str | None = "") -> go.Figure:
    t = theme()
    g = imp[imp["horizon"] == horizon].nlargest(top, "gain").iloc[::-1]
    fig = go.Figure(go.Bar(y=g["feature"], x=g["gain"], orientation="h", marker=dict(color=t.blue, line_width=0),
                           hovertemplate="%{y}: %{x:.4f}<extra></extra>"))
    fig.update_xaxes(title="XGBoost gain")
    _layout(fig, f"Top {top} features ({horizon}-day XGBoost)" if title == "" else title, 440, bargap=0.3)
    fig.update_layout(hovermode="closest")
    return fig


SELL_LABELS = {"sell_weekly": "sell weekly", "hold_until_end": "hold until the end",
               "model_guided": "model-guided (point forecast)", "dist_guided": "model-guided (distribution)",
               "sign_oracle_7d": "seven-day sign oracle (hindsight)", "oracle_upper_bound": "seven-day sign oracle (hindsight)"}


def selling(summary: dict, title: str | None = "") -> go.Figure:
    t = theme()
    s = pd.Series(summary["vs_sell_daily_pct"]).drop("sell_daily").rename(index=SELL_LABELS)
    colors = np.where(s >= 0, t.blue, t.red)
    fig = go.Figure(go.Bar(y=s.index, x=s.values, orientation="h", marker=dict(color=colors, line_width=0),
                           text=[f"{v:+.1f}%" for v in s.values], textposition="outside",
                           textfont=dict(color=t.text), hovertemplate="%{y}: %{x:+.2f}%<extra></extra>",
                           cliponaxis=False))
    fig.add_vline(x=0, line=dict(color=t.axis, width=1))
    lo, hi = min(s.min(), 0.0), max(s.max(), 0.0)
    pad = 0.12 * (hi - lo or 1.0)
    fig.update_xaxes(title="TAO received vs selling every day (%)", range=[lo - pad, hi + pad])
    default = f"Miner sell-timing backtest ({summary['period'][0]} to {summary['period'][1]})"
    _layout(fig, default if title == "" else title, 320, bargap=0.4)
    fig.update_layout(hovermode="closest")
    return fig


def rank_gate(daily: pd.DataFrame,
              title: str | None = "Emission-share rank among all subnets (lower is better)") -> go.Figure | None:
    t = theme()
    if "net_rank" not in daily or daily["net_rank"].isna().all():
        return None
    d = daily.dropna(subset=["net_rank"])
    fig = go.Figure(go.Scatter(x=d["date"], y=d["net_rank"], mode="lines", line=dict(color=t.blue, width=2),
                               hovertemplate="rank #%{y:.0f}<extra></extra>"))
    fig.add_hline(y=32, line=dict(color=t.axis, width=1), annotation_text="emission-gate bar: rank 32 (live from 2026-07-27)",
                  annotation_position="top left", annotation_font=dict(color=t.text2, size=11))
    fig.update_yaxes(autorange="reversed", title="rank by moving-price share")
    return _layout(fig, title, 320)


def oof_lines(oof: pd.DataFrame, title: str | None = None) -> go.Figure:
    """Out-of-sample prediction vs outcome (log returns) for one model and horizon."""
    t = theme()
    fig = go.Figure()
    fig.add_hline(y=0, line=dict(color=t.axis, width=1))
    fig.add_trace(go.Scatter(x=oof.index, y=oof["y_true"], mode="lines", name="Actual return",
                             line=dict(color=t.blue, width=1.5), hovertemplate="%{y:+.3f}<extra>actual</extra>"))
    fig.add_trace(go.Scatter(x=oof.index, y=oof["y_pred"], mode="lines", name="Predicted return",
                             line=dict(color=t.orange, width=2), hovertemplate="%{y:+.3f}<extra>predicted</extra>"))
    fig.update_yaxes(title="log return", tickformat="+.2f")
    _layout(fig, title, 340)
    return _legend_top(fig, 80 if title else 40)


# ------------------------------------------------------------- distribution forecasts
# fixed colour per model (colour follows the entity, never its rank)
PROB_MODELS = ["combo_crps", "combo_recal", "garch_fhs", "chronos3_mini", "chronos3_mini_cov", "chronos3_small",
               "lgbm_quantile", "qr_har"]
PROB_LABELS = {"combo_crps": "Combined (headline)", "combo_recal": "Combined + recalibrated (rejected)", "garch_fhs": "GJR-GARCH FHS",
               "chronos3_mini": "Chronos-3 mini", "chronos3_mini_cov": "Chronos-3 mini + flows",
               "chronos3_small": "Chronos-3 small", "lgbm_quantile": "LightGBM quantile",
               "qr_har": "Quantile regression", "rw_historical": "Random walk, historical spread (baseline)",
               "rw_ewma": "Random walk, EWMA volatility (baseline)"}


def _prob_color(model: str) -> str:
    return theme().series[PROB_MODELS.index(model)] if model in PROB_MODELS else theme().axis


def distribution_fan(daily: pd.DataFrame, pfc: pd.DataFrame, lookback: int = 60,
                     title: str | None = "7-day distribution forecast (CRPS-weighted model combination)") -> go.Figure:
    """Daily path forecast: median with 50% / 80% / 95% bands, plus recent history."""
    t = theme()
    f = pfc[pfc["freq"] == "1d"].sort_values("horizon")
    hist = daily.tail(lookback)
    x0 = pd.Timestamp(f["asof"].iloc[0])
    xs = [x0, *pd.to_datetime(f["target_time"])]
    c0 = float(f["last_close"].iloc[0])
    dark = t.name == "dark"
    fig = go.Figure()
    for lo, hi, alpha, name in [("q025", "q975", 0.16 if dark else 0.12, "95% range"),
                                ("q100", "q900", 0.30 if dark else 0.28, "80% range"),
                                ("q250", "q750", 0.50 if dark else 0.45, "50% range")]:
        fig.add_trace(go.Scatter(x=xs + xs[::-1], y=[c0, *f[hi]] + [*f[lo]][::-1] + [c0], fill="toself",
                                 mode="lines", fillcolor=t.band(alpha), line=dict(width=0), hoverinfo="skip", name=name))
    fig.add_trace(go.Scatter(x=hist["date"], y=hist["close"], mode="lines", line=dict(color=t.blue, width=2),
                             name="Actual", hovertemplate="%{y:.6f}<extra>actual</extra>"))
    cd = np.c_[f["q100"], f["q900"], f["q025"], f["q975"], f["prob_up"]]
    fig.add_trace(go.Scatter(x=xs, y=[c0, *f["median_price"]], mode="lines+markers",
                             line=dict(color=t.orange, width=2), marker=dict(size=8, line=dict(color=t.surface, width=2)),
                             customdata=np.vstack([[c0, c0, c0, c0, np.nan], cd]), name="Median",
                             hovertemplate="median %{y:.6f}<br>80%: %{customdata[0]:.6f} – %{customdata[1]:.6f}"
                                           "<br>95%: %{customdata[2]:.6f} – %{customdata[3]:.6f}"
                                           "<br>P(up) %{customdata[4]:.0%}<extra></extra>"))
    last = f.iloc[-1]
    for col, label in [("q900", "90th pct"), ("median_price", "median"), ("q100", "10th pct")]:
        fig.add_annotation(x=xs[-1], y=last[col], text=f"{label} {last[col]:.5f}", showarrow=False, xanchor="left",
                           xshift=8, font=dict(color=t.text, size=11))
    fig.update_yaxes(title="TAO per alpha")
    fig.update_xaxes(range=[hist["date"].iloc[0], xs[-1] + pd.Timedelta(days=max(4, lookback // 15))])
    _layout(fig, title, 440)
    _legend_top(fig, 80 if title else 40)
    fig.update_layout(margin=dict(r=110))
    return fig


def crps_skill(metrics: pd.DataFrame, freq: str = "1d", title: str | None = "") -> go.Figure:
    """CRPS skill by horizon, one line per model, against the stronger of the two random-walk baselines
    (historical spread or EWMA volatility) at each horizon; older metric files fall back to the RW skill."""
    t = theme()
    m = metrics[(metrics["freq"] == freq) & ~metrics["model"].isin(["rw_historical", "rw_ewma"])].copy()
    if "crps_skill" not in m:
        m["crps_skill"] = m["crps_skill_vs_rw"]
    unit = "day" if freq == "1d" else "×4h bar"
    fig = go.Figure()
    fig.add_hline(y=0, line=dict(color=t.axis, width=1, dash="dot"))
    for model in [x for x in PROB_MODELS if x in set(m["model"])]:
        g = m[m["model"] == model].sort_values("horizon")
        bold = model == "combo_crps"
        fig.add_trace(go.Scatter(
            x=g["horizon"], y=g["crps_skill"] * 100, mode="lines+markers", name=PROB_LABELS.get(model, model),
            line=dict(color=_prob_color(model), width=3 if bold else 2),
            marker=dict(size=8, line=dict(color=t.surface, width=2)),
            customdata=np.c_[g["dm_pvalue_crps"], g["coverage80"], g["width80_pct"]],
            hovertemplate="%{fullData.name}<br>skill %{y:+.1f}%<br>DM p %{customdata[0]:.3f}"
                          "<br>80% coverage %{customdata[1]:.0%} · width %{customdata[2]:.1f}%<extra></extra>"))
    fig.update_xaxes(title=f"horizon ({unit}s ahead)", dtick=1)
    fig.update_yaxes(title="CRPS skill vs baseline (%)", ticksuffix="%")
    default = f"Distribution accuracy by horizon ({freq}) - above 0 beats the stronger random-walk baseline"
    _layout(fig, default if title == "" else title, 420)
    fig.update_layout(showlegend=True, hovermode="closest",
                      legend=dict(orientation="v", x=1.02, y=1, font=dict(color=t.text2), bgcolor="rgba(0,0,0,0)"),
                      margin=dict(r=200))
    return fig


def calibration(calib: pd.DataFrame, freq: str, horizon: int,
                models=("combo_crps", "rw_historical"), title: str | None = "") -> go.Figure:
    """Reliability diagram: share of outcomes below each forecast quantile vs its nominal level."""
    t = theme()
    c = calib[(calib["freq"] == freq) & (calib["horizon"] == horizon)]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=t.axis, width=1, dash="dot"),
                             name="perfect", hoverinfo="skip"))
    for model in models:
        g = c[c["model"] == model]
        if g.empty:
            continue
        fig.add_trace(go.Scatter(x=g["level"], y=g["observed"], mode="lines+markers",
                                 name=PROB_LABELS.get(model, model), line=dict(color=_prob_color(model), width=2),
                                 marker=dict(size=8, line=dict(color=t.surface, width=2)),
                                 hovertemplate="nominal %{x:.3f}<br>observed %{y:.3f}<extra>%{fullData.name}</extra>"))
    fig.update_xaxes(title="forecast quantile level", range=[0, 1])
    fig.update_yaxes(title="observed share below", range=[0, 1])
    unit = "d" if freq == "1d" else "×4h"
    default = f"Calibration, {horizon}{unit} horizon (on the diagonal = honest probabilities)"
    _layout(fig, default if title == "" else title, 400)
    fig.update_layout(hovermode="closest")
    return _legend_top(fig, 40 if title is None else 80)
