"""Render a self-contained static HTML report (publishable on GitHub Pages)."""

from __future__ import annotations

import html
import json
from pathlib import Path

import pandas as pd

from alphacast.config import PROJECT_ROOT, Settings, load_regimes
from alphacast.evaluation.probabilistic import prob_text
from alphacast.viz import charts

CSS = """
body{font-family:Inter,Segoe UI,system-ui,sans-serif;color:#191919;background:#fafafa;margin:0}
main{max-width:1080px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:26px;margin:0 0 4px} h2{font-size:18px;margin:36px 0 8px}
p.sub{color:#666;margin:0 0 24px}
.card{background:#fff;border:1px solid #ececec;border-radius:10px;padding:12px 16px;margin:12px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.tile .k{color:#666;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.tile .v{font-size:24px;font-weight:600;margin-top:4px} .tile .d{color:#666;font-size:12px;margin-top:2px}
table{border-collapse:collapse;width:100%;font-size:13px} th,td{padding:6px 8px;border-bottom:1px solid #ececec;text-align:right}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){text-align:left} th{color:#666;font-weight:500}
.note{color:#666;font-size:13px}
"""


def _fig(fig) -> str:
    return f'<div class="card">{fig.to_html(full_html=False, include_plotlyjs=False, config={"displaylogo": False})}</div>'


def _table(df: pd.DataFrame) -> str:
    return f'<div class="card">{df.to_html(index=False, float_format=lambda v: f"{v:.4f}", border=0)}</div>'


def _tiles(items) -> str:
    cards = "".join(f'<div class="card tile"><div class="k">{html.escape(k)}</div><div class="v">{v}</div>'
                    f'<div class="d">{html.escape(d)}</div></div>' for k, v, d in items)
    return f'<div class="tiles">{cards}</div>'


def _distribution_sections(a: Path, daily: pd.DataFrame) -> list[str]:
    if not (a / "prob_forecast.parquet").exists():
        return []
    pfc = pd.read_parquet(a / "prob_forecast.parquet")
    pm = pd.read_parquet(a / "prob_metrics.parquet")
    pc = pd.read_parquet(a / "prob_calibration.parquet")
    f = pfc[pfc["freq"] == "1d"].sort_values("horizon")
    items = [("Last price", f"τ{f['last_close'].iloc[0]:.6f}", f"{pd.Timestamp(f['asof'].iloc[0]):%Y-%m-%d %H:%M} UTC")]
    for r in f[f["horizon"].isin([1, 3, 7])].itertuples():
        items.append((f"+{r.horizon} day median", f"τ{r.median_price:.6f}",
                      f"80%: {r.q100:.5f}–{r.q900:.5f} · P(up) {prob_text(r.prob_up, getattr(r, 'prob_up_bound', ''))}"
                      f" · P(−10%) {prob_text(r.prob_down_10pct, getattr(r, 'prob_down_10pct_bound', ''))}"))
    sk = pm[(pm["freq"] == "1d") & (pm["model"] == "combo_crps")].sort_values("horizon")
    acc = pd.DataFrame({"horizon (days)": sk["horizon"], "80% range held": sk["coverage80"],
                        "95% range held": sk["coverage95"], "avg 80% width %": sk["width80_pct"],
                        "median abs error %": sk["median_mape_pct"],
                        "CRPS skill vs stronger baseline": sk.get("crps_skill", sk["crps_skill_vs_rw"]),
                        "DM p-value (two-sided)": sk["dm_pvalue_crps"]})
    out = ["<h2>Distribution forecast (headline)</h2>",
           '<p class="note">Median and probability ranges from a CRPS-weighted combination of '
           "GJR-GARCH filtered historical simulation, quantile regression, LightGBM quantile boosting and "
           "zero-shot Chronos-3. All accuracy figures below come from a look-ahead-free walk-forward backtest.</p>",
           _tiles(items), _fig(charts.distribution_fan(daily, pfc)), _table(acc),
           _fig(charts.crps_skill(pm, "1d")), _fig(charts.calibration(pc, "1d", 1)), _fig(charts.calibration(pc, "1d", 7))]
    if (pm["freq"] == "4h").any():
        out += ["<h2>4-hour experiment</h2>", _fig(charts.crps_skill(pm, "4h")),
                _table(pm[(pm["freq"] == "4h") & pm["model"].isin(["rw_historical", "rw_ewma", "combo_crps", "garch_fhs"])]
                       [[c for c in ["horizon", "model", "baseline", "crps_skill", "skill_lo95", "skill_hi95",
                                     "crps_skill_vs_rw", "dm_pvalue_crps", "coverage80", "width80_pct",
                         "median_r2_vs_rw", "median_direction_acc"] if c in pm]])]
    return out


def render(settings: Settings, out_dir: Path | None = None) -> Path:
    a, p = settings.artifacts_dir, settings.processed_dir
    daily = pd.read_parquet(p / "silver_daily.parquet")
    metrics = pd.read_parquet(a / "model_metrics.parquet")
    fc = pd.read_parquet(a / "forecasts.parquet")
    imp = pd.read_parquet(a / "feature_importance.parquet")
    cov = pd.read_parquet(a / "interval_coverage.parquet")
    sell = json.loads((a / "selling_backtest.json").read_text()) if (a / "selling_backtest.json").exists() else None

    last = daily.iloc[-1]
    tiles = [("Last close", f"τ{last.close:.5f}", f"{pd.Timestamp(last.date).date()} UTC")]
    for r in fc.sort_values("horizon").itertuples():
        chg = 100 * (r.pred_price / r.last_close - 1)
        tiles.append((f"{r.horizon}-day forecast", f"τ{r.pred_price:.5f}",
                      f"{chg:+.1f}% · 80%: {r.lo80:.5f}–{r.hi80:.5f} · P(up) {r.prob_up:.0%}"))
    tiles_html = "".join(f'<div class="card tile"><div class="k">{html.escape(k)}</div><div class="v">{v}</div>'
                         f'<div class="d">{html.escape(d)}</div></div>' for k, v, d in tiles)

    reg = metrics[metrics["kind"] == "regressor"][["horizon", "model", "rmse", "mae", "r2_oos_vs_rw",
                                                    "directional_accuracy", "dm_pvalue_vs_rw", "n"]]
    clf = metrics[metrics["kind"] == "classifier"][["horizon", "model", "roc_auc", "brier", "brier_climatology",
                                                     "directional_accuracy", "n"]]
    sections = _distribution_sections(a, daily) + [
        "<h2>Point-forecast stack</h2>", f'<div class="tiles">{tiles_html}</div>', _fig(charts.forecast_fan(daily, fc)),
        '<p class="note">Rolling, look-ahead-free conformal coverage (target 80% / 95%): '
        + ", ".join(f"{int(r.horizon)}d {r.coverage80:.0%} / {r.coverage95:.0%}" for r in cov.itertuples()) + "</p>",
        "<h2>Price history</h2>", _fig(charts.price_history(daily, load_regimes())), _fig(charts.net_flow(daily)),
    ]
    if (fig := charts.rank_gate(daily)) is not None:
        sections.append(_fig(fig))
    sections += ["<h2>Model evaluation (walk-forward, out-of-sample)</h2>", _fig(charts.leaderboard(metrics)),
                 _table(reg), "<h2>Direction classifiers</h2>", _table(clf),
                 "<h2>Stacked ensemble</h2>", _fig(charts.stack_weights(fc)),
                 "<h2>What drives the model</h2>", _fig(charts.feature_importance(imp, max(settings.horizons)))]
    if sell:
        sections += ["<h2>Does it help a miner?</h2>", _fig(charts.selling(sell)),
                     f'<p class="note">Daily emission of {sell["daily_alpha"]:.0f} alpha, sold against the pool with '
                     f'price impact; model-guided holds while the {sell["horizon"]}-day forecast is positive '
                     f'(max {sell["max_hold_days"]} days). Sales execute at the '
                     f'{sell.get("execution", "pool snapshot of the signal")}. The seven-day sign oracle holds with '
                     'hindsight while the realised 7-day return is positive; it is not an upper bound.</p>']

    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>alphacast · SN{settings.netuid} alpha forecast</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script><style>{CSS}</style></head>
<body><main><h1>Bittensor SN{settings.netuid} alpha price forecast</h1>
<p class="sub">Generated {pd.Timestamp.now(tz="UTC"):%Y-%m-%d %H:%M} UTC from on-chain pool data.
Research project, not financial advice.</p>{''.join(sections)}</main></body></html>"""
    out_dir = out_dir or PROJECT_ROOT / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "index.html"
    path.write_text(page, encoding="utf-8")
    return path
