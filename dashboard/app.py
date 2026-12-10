"""Streamlit dashboard: `streamlit run dashboard/app.py`."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

from alphacast.config import get_settings, load_regimes
from alphacast.evaluation.probabilistic import prob_text
from alphacast.storage import snapshot
from alphacast.viz import charts
from alphacast.viz.charts import PROB_LABELS

st.set_page_config(page_title="alphacast · SN61 alpha outlook", page_icon=":material/insights:", layout="wide",
                   initial_sidebar_state="expanded")
# Light or dark follows the visitor's system setting (or their pick in the app menu). The page
# styling below switches by itself (CSS light-dark()); charts are drawn for the mode the browser
# reports on each run, on a transparent background so the card behind them shows through.
_mode = "light" if st.context.theme.type == "light" else "dark"
_FONT = '"Source Sans", "Source Sans Pro", system-ui, -apple-system, "Segoe UI", sans-serif'
charts.use_theme(charts.DARK if _mode == "dark" else replace(charts.LIGHT, paper="rgba(0,0,0,0)", font=_FONT))
# a local pipeline run if there is one, else the committed snapshot (hosted deploys run from a fresh clone)
s, _ = snapshot.resolve(get_settings())
a, p = s.artifacts_dir, s.processed_dir
ARTIFACTS = ["model_metrics", "forecasts", "feature_importance", "oof_predictions",
             "prob_forecast", "prob_metrics", "prob_calibration"]
REPO = "https://github.com/minion1227/alphacast"

st.html("""<style>
:root, .stApp {
  /* light-dark(): first value in light mode, second in dark. Streamlit sets color-scheme on .stApp. */
  --ac-card: light-dark(#ffffff, #191919);
  --ac-border: light-dark(rgba(11,11,11,.10), rgba(255,255,255,.09));
  --ac-hair: light-dark(rgba(11,11,11,.07), rgba(255,255,255,.06));
  --ac-text: light-dark(#191919, #efefef); --ac-text2: light-dark(#666666, #9c9c9c);
  --ac-blue: light-dark(#1b65c0, #338ced);               /* blue used as text (eyebrows, links) */
  --ac-orange: light-dark(#f47230, #e76624);
  --ac-up: light-dark(#006c10, #53c556); --ac-down: light-dark(#c9302f, #eb6263);  /* always with an arrow and a sign */
  --ac-up-bg: light-dark(rgba(10,172,35,.11), rgba(83,197,86,.13));
  --ac-down-bg: light-dark(rgba(220,60,61,.10), rgba(235,98,99,.13));
  --ac-flat-bg: light-dark(rgba(11,11,11,.06), rgba(255,255,255,.07));
  --ac-tint: light-dark(rgba(37,125,224,.09), rgba(51,140,237,.16));
  --ac-tint-end: light-dark(rgba(37,125,224,.02), rgba(51,140,237,.03));
  --ac-tint-line: light-dark(rgba(37,125,224,.32), rgba(51,140,237,.38));
  --ac-r95: light-dark(rgba(37,125,224,.20), rgba(51,140,237,.22));
  --ac-r80: light-dark(rgba(37,125,224,.62), rgba(51,140,237,.60));
  --ac-now: light-dark(rgba(11,11,11,.50), rgba(255,255,255,.55));
  --ac-grid: light-dark(#ececec, #303030);
}
.block-container { padding-top: 4.2rem; padding-bottom: 3rem; max-width: 1320px; }
.ac-hero { margin-bottom: 1.1rem; }
.ac-eyebrow { color: var(--ac-blue); text-transform: uppercase; letter-spacing: .09em; font-size: .78rem; font-weight: 700; }
.ac-hero h1 { font-size: 2.45rem; line-height: 1.15; margin: .25rem 0 .35rem; padding: 0; font-weight: 700; }
.ac-sub { color: var(--ac-text2); font-size: 1.05rem; max-width: 820px; margin: 0 0 .8rem; }
.ac-chips { display: flex; flex-wrap: wrap; gap: .45rem; }
.ac-chip { padding: .22rem .75rem; border: 1px solid var(--ac-border); border-radius: 999px; font-size: .82rem;
           color: var(--ac-text2); background: var(--ac-card); }
.ac-chip b { color: var(--ac-text); font-weight: 600; }
.ac-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin: .4rem 0 1.2rem; }
.ac-card { background: var(--ac-card); border: 1px solid var(--ac-border); border-radius: 14px; padding: 16px 18px; }
.ac-card .lbl { color: var(--ac-text2); font-size: .86rem; }
.ac-card .val { color: var(--ac-text); font-size: 1.85rem; font-weight: 650; margin: .2rem 0 .3rem; }
.ac-card .foot { color: var(--ac-text2); font-size: .83rem; margin-top: .35rem; }
.ac-pill { display: inline-block; padding: .06rem .55rem; border-radius: 999px; font-size: .8rem; font-weight: 600; }
.ac-pill.up { color: var(--ac-up); background: var(--ac-up-bg); }
.ac-pill.down { color: var(--ac-down); background: var(--ac-down-bg); }
.ac-pill.flat { color: var(--ac-text2); background: var(--ac-flat-bg); }
.ac-callout { background: linear-gradient(135deg, var(--ac-tint), var(--ac-tint-end));
              border: 1px solid var(--ac-tint-line); border-radius: 14px; padding: 18px 22px; margin: .2rem 0 1rem; }
.ac-callout .k { color: var(--ac-blue); font-weight: 700; font-size: .8rem; text-transform: uppercase; letter-spacing: .08em; }
.ac-callout p { margin: .35rem 0 0; font-size: 1.06rem; color: var(--ac-text); }
.ac-callout p.muted { color: var(--ac-text2); font-size: .95rem; }
.ac-days { background: var(--ac-card); border: 1px solid var(--ac-border); border-radius: 14px; padding: 6px 18px 12px; }
.ac-day { display: grid; grid-template-columns: 140px 110px 90px 150px minmax(200px, 1fr) 80px; gap: 14px; align-items: center;
          padding: 11px 0; border-bottom: 1px solid var(--ac-hair); font-variant-numeric: tabular-nums; }
.ac-day:last-child { border-bottom: none; }
.ac-day.head { color: var(--ac-text2); font-size: .78rem; text-transform: uppercase; letter-spacing: .06em; padding: 10px 0 6px; }
.ac-day .when b { display: block; color: var(--ac-text); font-weight: 600; }
.ac-day .when small { color: var(--ac-text2); }
.ac-day .num { color: var(--ac-text); font-weight: 600; }
.ac-rb { position: relative; height: 28px; }
.ac-rb .r95 { position: absolute; top: 9px; height: 10px; border-radius: 5px; background: var(--ac-r95); }
.ac-rb .r80 { position: absolute; top: 9px; height: 10px; border-radius: 5px; background: var(--ac-r80); }
.ac-rb .med { position: absolute; top: 6px; width: 12px; height: 12px; margin-left: -6px; margin-top: 1px; border-radius: 50%;
              background: var(--ac-orange); border: 2px solid var(--ac-card); box-sizing: content-box; }
.ac-rb .now { position: absolute; top: 2px; height: 24px; border-left: 2px dashed var(--ac-now); }
.ac-day .rng { color: var(--ac-text2); font-size: .9rem; }
.ac-legend { color: var(--ac-text2); font-size: .8rem; margin: .5rem 0 0; }
.ac-legend i { display: inline-block; vertical-align: middle; margin: 0 .3rem 0 .9rem; }
.ac-sec { font-size: 1.2rem; font-weight: 650; margin: 1.4rem 0 .15rem; color: var(--ac-text); }
.ac-sec-sub { color: var(--ac-text2); font-size: .92rem; margin: 0 0 .6rem; }
.ac-src { display: inline-block; font-size: .74rem; color: var(--ac-blue); border: 1px solid var(--ac-tint-line);
          border-radius: 999px; padding: .02rem .55rem; margin-bottom: .35rem; }
[class*="st-key-card"] { background: var(--ac-card); border-radius: 14px; border-color: var(--ac-border) !important; }
[data-testid="stSidebar"] { border-right: 1px solid var(--ac-border); }
[data-testid="stSidebarNav"] a { border-radius: 8px; }
.ac-side { background: var(--ac-card); border: 1px solid var(--ac-border); border-radius: 12px; padding: 14px 16px;
           margin-top: .4rem; font-variant-numeric: tabular-nums; }
.ac-side .lbl { color: var(--ac-text2); font-size: .8rem; }
.ac-side .v { color: var(--ac-text); font-size: 1.5rem; font-weight: 650; margin: .1rem 0; }
.ac-side .s { color: var(--ac-text2); font-size: .76rem; margin-bottom: .5rem; }
.ac-side .row { display: flex; justify-content: space-between; gap: .5rem; padding: .38rem 0; font-size: .84rem;
                border-top: 1px solid var(--ac-hair); color: var(--ac-text2); }
.ac-side .row b { color: var(--ac-text); font-weight: 600; white-space: nowrap; }
.ac-side-links { font-size: .84rem; margin: .9rem 0 .3rem; color: var(--ac-text2); }
.ac-side-links a { color: var(--ac-blue); text-decoration: none; }
.ac-side-note { font-size: .76rem; color: var(--ac-text2); }
/* chart text and grid follow the mode at once; the next run redraws the charts in it fully */
.js-plotly-plot .xtick text, .js-plotly-plot .ytick text, .js-plotly-plot .g-xtitle text, .js-plotly-plot .g-ytitle text,
.js-plotly-plot .legendtext, .js-plotly-plot .legendtitletext { fill: var(--ac-text2) !important; }
.js-plotly-plot .gtitle, .js-plotly-plot .annotation-text { fill: var(--ac-text) !important; }
.js-plotly-plot .gridlayer path { stroke: var(--ac-grid) !important; }
@media (max-width: 900px) { .ac-day { grid-template-columns: 100px 95px 80px 1fr; } .ac-day > :nth-child(5), .ac-day > :last-child { display: none; } }
</style>""")


# ------------------------------------------------------------------ data
@st.cache_data(ttl=600)
def load():
    out = {"daily": pd.read_parquet(p / "silver_daily.parquet")}
    for name in ARTIFACTS:
        f = a / f"{name}.parquet"
        out[name] = pd.read_parquet(f) if f.exists() else None
    sb = a / "selling_backtest.json"
    out["selling"] = json.loads(sb.read_text()) if sb.exists() else None
    return out


# ------------------------------------------------------------------ helpers
def tau(x: float, d: int = 6) -> str:
    return f"τ{x:.{d}f}"


def chg(x: float, base: float) -> float:
    return 100 * (x / base - 1)


def pill(v: float, eps: float = 0.05) -> str:
    if abs(v) < eps:
        return '<span class="ac-pill flat">→ 0.0%</span>'
    cls, arrow = ("up", "↑") if v > 0 else ("down", "↓")
    return f'<span class="ac-pill {cls}">{arrow} {v:+.1f}%</span>'


def card(label: str, value: str, extra: str = "", foot: str = "") -> str:
    return (f'<div class="ac-card"><div class="lbl">{label}</div><div class="val">{value}</div>{extra}'
            f'{f"<div class=foot>{foot}</div>" if foot else ""}</div>')


def grid(cards: list[str]) -> None:
    st.markdown(f'<div class="ac-grid">{"".join(cards)}</div>', unsafe_allow_html=True)


def section(title: str, sub: str = "") -> None:
    st.markdown(f'<div class="ac-sec">{title}</div>' + (f'<div class="ac-sec-sub">{sub}</div>' if sub else ""),
                unsafe_allow_html=True)


def show(fig) -> None:
    st.plotly_chart(fig, theme=None, width="stretch",
                    config={"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"]})


def leaning(p_up: float) -> str:
    if p_up >= 0.56:
        return "tilted upward"
    if p_up <= 0.44:
        return "tilted downward"
    return "a toss-up: a rise and a fall are about equally likely"


def when(ts: pd.Timestamp, h: int, freq: str) -> tuple[str, str]:
    if freq == "1d":
        return ("Tomorrow" if h == 1 else f"In {h} days"), f"{ts:%a %d %b}"
    return f"In {4 * h} hours", f"{ts:%a %d %b, %H:%M} UTC"


def range_rows(f: pd.DataFrame, freq: str) -> str:
    """Per-horizon rows: median, change and an 80% / 95% range bar on a shared scale."""
    lo, hi = float(f["q025"].min()), float(f["q975"].max())
    pad = (hi - lo) * 0.04
    lo, hi = lo - pad, hi + pad

    def x(v: float) -> float:
        return 100 * (v - lo) / (hi - lo)

    c0 = float(f["last_close"].iloc[0])
    rows = ['<div class="ac-day head"><span>Horizon</span><span>Median</span><span>Change</span>'
            '<span>80% range</span><span>On a shared scale</span><span>Chance up</span></div>']
    for r in f.itertuples():
        w, dt = when(pd.Timestamp(r.target_time), int(r.horizon), freq)
        bar = (f'<div class="ac-rb"><div class="r95" style="left:{x(r.q025):.2f}%;width:{x(r.q975) - x(r.q025):.2f}%"></div>'
               f'<div class="r80" style="left:{x(r.q100):.2f}%;width:{x(r.q900) - x(r.q100):.2f}%"></div>'
               f'<div class="now" style="left:{x(c0):.2f}%"></div>'
               f'<div class="med" style="left:{x(r.median_price):.2f}%"></div>'
               '</div>')
        rows.append(f'<div class="ac-day"><span class="when"><b>{w}</b><small>{dt}</small></span>'
                    f'<span class="num">{tau(r.median_price)}</span><span>{pill(chg(r.median_price, c0))}</span>'
                    f'<span class="rng">{r.q100:.5f} – {r.q900:.5f}</span>{bar}<span class="num">{r.prob_up:.0%}</span></div>')
    legend = ('<div class="ac-legend">'
              '<i style="width:22px;height:8px;border-radius:4px;background:var(--ac-r80)"></i>80% range'
              '<i style="width:22px;height:8px;border-radius:4px;background:var(--ac-r95)"></i>95% range'
              '<i style="width:10px;height:10px;border-radius:50%;background:var(--ac-orange)"></i>median'
              '<i style="height:14px;border-left:2px dashed var(--ac-now)"></i>current price</div>')
    return f'<div class="ac-days">{"".join(rows)}</div>{legend}'


def accuracy_table(pm: pd.DataFrame, freq: str, model: str = "combo_crps") -> pd.DataFrame:
    sk = pm[(pm["freq"] == freq) & (pm["model"] == model)].sort_values("horizon")
    unit = (lambda h: f"{h} day" + ("s" if h > 1 else "")) if freq == "1d" else (lambda h: f"{4 * h} hours")
    return pd.DataFrame({
        "Horizon": [unit(int(h)) for h in sk["horizon"]],
        "80% range held": sk["coverage80"].to_numpy() * 100,
        "95% range held": sk["coverage95"].to_numpy() * 100,
        "Typical 80% width": sk["width80_pct"].to_numpy(),
        "Median miss": sk["median_mape_pct"].to_numpy(),
        "Better than random walk": sk["crps_skill_vs_rw"].to_numpy() * 100,
        "Statistically solid?": ["yes" if v < 0.05 else "not yet" for v in sk["dm_pvalue_crps"]],
    })


ACC_CONFIG = {
    "80% range held": st.column_config.ProgressColumn(
        help="How often the real price landed inside the 80% range. Close to 80% means the ranges are honest.",
        format="%.1f%%", min_value=0, max_value=100),
    "95% range held": st.column_config.ProgressColumn(
        help="How often the real price landed inside the 95% range. Close to 95% means honest.",
        format="%.1f%%", min_value=0, max_value=100),
    "Typical 80% width": st.column_config.NumberColumn(
        help="Average width of the 80% range as a share of the price. Narrower is more useful.", format="%.1f%%"),
    "Median miss": st.column_config.NumberColumn(
        help="Typical distance between the median forecast and the real price.", format="%.2f%%"),
    "Better than random walk": st.column_config.NumberColumn(
        help="CRPS skill: how much better the whole forecast distribution scored than a random walk with "
             "historical volatility. Above 0 beats it.", format="%+.1f%%"),
    "Statistically solid?": st.column_config.TextColumn(
        help="Diebold-Mariano test on CRPS: 'yes' when p < 0.05, i.e. the edge is unlikely to be luck."),
}


# ------------------------------------------------------------------ page
d = load()
daily = d["daily"]
pfc, pm, pc = d["prob_forecast"], d["prob_metrics"], d["prob_calibration"]
f1 = pfc[pfc["freq"] == "1d"].sort_values("horizon") if pfc is not None else None
asof = pd.Timestamp(f1["asof"].iloc[0]) if f1 is not None else pd.Timestamp(daily["date"].max())
n_oos = int(pm.loc[(pm["model"] == "combo_crps") & (pm["freq"] == "1d"), "n"].max()) if pm is not None else None
CHIPS = [f"Data to <b>{asof:%d %b %Y}, {asof:%H:%M} UTC</b>", "7 models combined",
         *([f"Backtested on <b>{n_oos}</b> out-of-sample days"] if n_oos else []), "Not financial advice"]



def header(title: str, sub: str, chips: list[str] | None = None) -> None:
    chip_html = f'<div class="ac-chips">{"".join(f"<span class=ac-chip>{c}</span>" for c in chips)}</div>' if chips else ""
    st.markdown(
        f'<div class="ac-hero"><div class="ac-eyebrow">Bittensor · Subnet {s.netuid} (RedTeam) · dTAO alpha token</div>'
        f'<h1>{title}</h1><p class="ac-sub">{sub}</p>{chip_html}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ 7-day outlook
def page_outlook() -> None:
    header("7-day outlook",
           "Where the SN61 alpha price is likely to be over the next week, shown as ranges rather than a "
           "single guess. Built from on-chain pool data and tested day by day without look-ahead.", CHIPS)
    if f1 is None:
        st.warning("No forecast yet. Run `alphacast train-prob` first.")
    else:
        c0 = float(f1["last_close"].iloc[0])
        r1, r7 = f1.iloc[0], f1.iloc[-1]
        st.markdown(
            '<div class="ac-callout"><div class="k">Bottom line</div>'
            f'<p>Over the next 7 days the model expects the price to end near <b>{tau(r7.median_price)}</b> '
            f'({chg(r7.median_price, c0):+.1f}%), with an <b>80% chance</b> it lands between '
            f'<b>{tau(r7.q100, 5)}</b> and <b>{tau(r7.q900, 5)}</b> '
            f'({chg(r7.q100, c0):+.0f}% to {chg(r7.q900, c0):+.0f}%).</p>'
            f'<p class="muted">The direction is {leaning(r7.prob_up)} ({r7.prob_up:.0%} chance of ending higher). '
            'Treat the ranges as the useful part: in backtests they held about as often as promised, '
            'while the day-to-day direction stayed close to a coin flip.</p></div>',
            unsafe_allow_html=True)
        grid([
            card("Current price", tau(c0), foot=f"TAO per alpha · {asof:%d %b %Y, %H:%M} UTC"),
            card(f"Tomorrow · {pd.Timestamp(r1.target_time):%a %d %b}", tau(r1.median_price),
                 pill(chg(r1.median_price, c0)), f"80% range {r1.q100:.5f} – {r1.q900:.5f}"),
            card(f"In 7 days · {pd.Timestamp(r7.target_time):%a %d %b}", tau(r7.median_price),
                 pill(chg(r7.median_price, c0)), f"80% range {r7.q100:.5f} – {r7.q900:.5f}"),
            card("Chance of a 10%+ move in 7 days",
                 f"{prob_text(r7.prob_down_10pct, getattr(r7, 'prob_down_10pct_bound', ''))} ↓ · "
                 f"{prob_text(r7.prob_up_10pct, getattr(r7, 'prob_up_10pct_bound', ''))} ↑",
                 foot="Probability of ending at least 10% below / above today's price"),
        ])

        section("Day by day", "Median forecast and the range the price should land in, for each of the next 7 days.")
        st.markdown(range_rows(f1, "1d"), unsafe_allow_html=True)

        section("Forecast chart", "Recent price (blue) and the forecast fan: darker bands are more likely. "
                                  "Hover for exact values.")
        with st.container(border=True, key="card-fan"):
            spans = {"1 month": 30, "2 months": 60, "3 months": 90, "6 months": 180, "1 year": 365}
            pick = st.segmented_control("History shown", list(spans), default="2 months", key="fan_span",
                                        label_visibility="collapsed") or "2 months"
            show(charts.distribution_fan(daily, pfc, spans[pick], title=None))

        if pm is not None:
            section("How reliable have these ranges been?",
                    "Scored on every day of the out-of-sample backtest. Hover a column name for what it means.")
            acc = accuracy_table(pm, "1d")
            solid = [h for h, v in zip(acc["Horizon"], acc["Statistically solid?"], strict=True) if v == "yes"]
            grid([
                card("80% ranges held (1 day ahead)", f"{acc['80% range held'].iloc[0]:.0f}%",
                     foot="Target: 80%. Close means the ranges are honest."),
                card("Better than a random walk (1 day)", f"{acc['Better than random walk'].iloc[0]:+.1f}%",
                     foot="CRPS skill; above 0 beats the standard baseline."),
                card("Edge is statistically solid up to", solid[-1] if solid else "n/a",
                     foot="Beyond that the forecast is about as good as the baseline."),
            ])
            st.dataframe(acc, hide_index=True, width="stretch", column_config=ACC_CONFIG)

        with st.expander("Full quantile table (every 5th percentile, TAO per alpha)"):
            qc = [c for c in f1.columns if c.startswith("q")]
            qt = f1.set_index("horizon")[["target_time", *qc]].rename(
                columns={c: f"{int(c[1:]) / 10:g}%" for c in qc}).rename_axis("days ahead")
            st.dataframe(qt, width="stretch", column_config={"target_time": st.column_config.DatetimeColumn(
                "target", format="ddd D MMM")} | {c: st.column_config.NumberColumn(format="%.6f")
                                                  for c in qt.columns if c != "target_time"})
        fc = d["forecasts"]
        if fc is not None:
            with st.expander("Point-forecast stack (the original single-number models)"):
                show(charts.forecast_fan(daily, fc, 60))
                show(charts.stack_weights(fc))

# ------------------------------------------------------------------ next 24 hours
def page_intraday() -> None:
    header("Next 24 hours",
           "A short-range outlook built on 4-hour on-chain bars.")
    f4 = pfc[pfc["freq"] == "4h"].sort_values("horizon") if pfc is not None else None
    if f4 is None or f4.empty:
        st.info("No intraday forecast yet. Run `alphacast train-prob --intraday`.")
    else:
        c0 = float(f4["last_close"].iloc[0])
        t0 = pd.Timestamp(f4["asof"].iloc[0])
        last = f4.iloc[-1]
        st.markdown(
            '<div class="ac-callout"><div class="k">Next 24 hours</div>'
            f'<p>By {pd.Timestamp(last.target_time):%a %H:%M} UTC the price should most likely sit between '
            f'<b>{tau(last.q100, 5)}</b> and <b>{tau(last.q900, 5)}</b> (80% range, '
            f'{chg(last.q100, c0):+.1f}% to {chg(last.q900, c0):+.1f}%).</p>'
            '<p class="muted">Built on 4-hour bars. Best used as a guide to how much the price may swing, '
            'not to which way it will go.</p></div>', unsafe_allow_html=True)
        grid([card("Current price", tau(c0), foot=f"{t0:%d %b %Y, %H:%M} UTC")] + [
            card(f"{when(pd.Timestamp(r.target_time), int(r.horizon), '4h')[0]} · "
                 f"{pd.Timestamp(r.target_time):%H:%M} UTC", tau(r.median_price),
                 pill(chg(r.median_price, c0)), f"80% range {r.q100:.5f} – {r.q900:.5f} · {r.prob_up:.0%} chance up")
            for r in f4.itertuples()])
        section("Range by horizon")
        st.markdown(range_rows(f4, "4h"), unsafe_allow_html=True)
        if pm is not None:
            section("How reliable the intraday ranges have been")
            st.dataframe(accuracy_table(pm, "4h"), hide_index=True, width="stretch", column_config=ACC_CONFIG)
            with st.container(border=True, key="card-skill4h"):
                st.markdown("**Accuracy by horizon, per model** · above 0 beats a random walk")
                show(charts.crps_skill(pm, "4h", title=None))

# ------------------------------------------------------------------ market history
def page_history() -> None:
    header("Market history",
           "Price, staking flows and emission rank, with the protocol changes that shaped them.")
    spans = {"3 months": 90, "6 months": 182, "1 year": 365, "All": None}
    pick = st.segmented_control("Period", list(spans), default="6 months", key="hist_span",
                                label_visibility="collapsed") or "6 months"
    n = spans[pick]
    h = daily if n is None else daily[daily["date"] >= daily["date"].max() - pd.Timedelta(days=n)]
    c_now = float(daily["close"].iloc[-1])
    c30 = float(daily["close"].iloc[-31]) if len(daily) > 30 else float(daily["close"].iloc[0])
    hi_row = h.loc[h["close"].idxmax()]
    lo_row = h.loc[h["close"].idxmin()]
    flow30 = float(daily["net_tao_flow"].tail(30).sum())
    grid([
        card("Last close", tau(c_now), pill(chg(c_now, c30)), "change over the last 30 days"),
        card(f"High ({pick.lower()})", tau(float(hi_row.close)), foot=f"{pd.Timestamp(hi_row.date):%d %b %Y}"),
        card(f"Low ({pick.lower()})", tau(float(lo_row.close)), foot=f"{pd.Timestamp(lo_row.date):%d %b %Y}"),
        card("Net TAO flow, last 30 days", f"{flow30:+,.0f} τ",
             foot="Staked minus unstaked, excluding emission. Positive = buying pressure."),
    ])
    with st.container(border=True, key="card-price"):
        st.markdown("**Alpha price** · grey lines mark protocol changes that shift how emissions work")
        show(charts.price_history(h, load_regimes(), title=None))
    with st.container(border=True, key="card-flow"):
        st.markdown("**Net TAO flow into the pool** · blue = net staking (buying), red = net unstaking (selling)")
        show(charts.net_flow(h, title=None))
    if (fig := charts.rank_gate(h, title=None)) is not None:
        with st.container(border=True, key="card-rank"):
            st.markdown("**Emission-share rank among all subnets** · lower is better; above the line earns emission")
            show(fig)
    with st.expander("Daily data table"):
        st.dataframe(h.iloc[::-1], width="stretch", hide_index=True)
        st.download_button("Download CSV", h.to_csv(index=False).encode(), f"sn{s.netuid}_daily.csv", "text/csv",
                           icon=":material/download:")

# ------------------------------------------------------------------ model accuracy
def page_accuracy() -> None:
    header("Model accuracy",
           "How every model scored out of sample, and how the headline forecast is put together.")
    if pm is not None:
        st.markdown(
            '<div class="ac-callout"><div class="k">How the forecasts are scored</div>'
            '<p>Every model forecasts a full range of outcomes, and is scored with CRPS, which rewards ranges that '
            'are both tight and right. "Skill" is how much better a model scored than a random walk that only '
            'knows past volatility; above 0 beats it.</p>'
            '<p class="muted">The headline forecast blends the models with weights chosen out of sample, so it is '
            'never tuned on the days it is scored on.</p></div>', unsafe_allow_html=True)
        with st.container(border=True, key="card-skill"):
            st.markdown("**Forecast skill by horizon** · thick line = the combined headline forecast")
            show(charts.crps_skill(pm, "1d", title=None))

        section("Compare models at one horizon")
        hs = sorted(int(x) for x in pm.loc[pm["freq"] == "1d", "horizon"].unique())
        hc = st.segmented_control("Horizon", [f"{x} day{'s' if x > 1 else ''}" for x in hs], default="1 day",
                                  key="cal_h", label_visibility="collapsed") or "1 day"
        hz = int(hc.split()[0])
        left, right = st.columns([1, 1.15], gap="medium")
        with left, st.container(border=True, key="card-calib"):
            st.markdown("**Calibration** · on the dotted diagonal = honest probabilities")
            show(charts.calibration(pc, "1d", hz, title=None))
        with right:
            mt = pm[(pm["freq"] == "1d") & (pm["horizon"] == hz)].copy()
            mt["Model"] = mt["model"].map(PROB_LABELS).fillna(mt["model"])
            mt = mt.sort_values("crps_skill_vs_rw", ascending=False)
            st.markdown("**All models at this horizon** · best first")
            st.dataframe(pd.DataFrame({
                "Model": mt["Model"], "Skill": mt["crps_skill_vs_rw"] * 100,
                "p-value": mt["dm_pvalue_crps"].map(lambda v: "baseline" if pd.isna(v) else f"{v:.3f}"),
                "80% held": mt["coverage80"] * 100, "80% width": mt["width80_pct"],
            }), hide_index=True, width="stretch", height=36 * (len(mt) + 1) + 4, column_config={
                "Model": st.column_config.TextColumn(width="medium"),
                "Skill": st.column_config.NumberColumn(format="%+.1f%%", help="CRPS skill vs the random walk"),
                "p-value": st.column_config.TextColumn(help="Diebold-Mariano test vs the random walk; < 0.05 = solid"),
                "80% held": st.column_config.NumberColumn(format="%.1f%%", help="Target 80%"),
                "80% width": st.column_config.NumberColumn(format="%.1f%%", help="Average range width")})

    m = d["model_metrics"]
    if m is not None:
        with st.expander("Point-forecast models (original stack): leaderboard, drivers, predictions"):
            show(charts.leaderboard(m))
            hs_p = sorted(int(x) for x in m["horizon"].unique())
            hp = st.selectbox("Horizon (days)", hs_p, key="pt_h")
            show(charts.feature_importance(d["feature_importance"], hp))
            oof = d["oof_predictions"]
            models = sorted(oof["model"].unique())
            model = st.selectbox("Out-of-sample predictions for", models,
                                 index=models.index("stack_nnls") if "stack_nnls" in models else 0)
            sub = oof[(oof["model"] == model) & (oof["horizon"] == hp)].set_index("date")[["y_true", "y_pred"]]
            show(charts.oof_lines(sub, title=f"{model}: predicted vs actual {hp}-day log return"))
            st.dataframe(m, width="stretch", hide_index=True)

# ------------------------------------------------------------------ miner strategy
NAMES = {"sell_daily": "Sell every day", "sell_weekly": "Sell once a week", "hold_until_end": "Hold until the end",
         "model_guided": "Hold while the point forecast is up", "dist_guided": "Hold while the odds favour a rise",
         "sign_oracle_7d": "Seven-day sign oracle (hindsight)", "oracle_upper_bound": "Seven-day sign oracle (hindsight)"}
ORACLES = ("sign_oracle_7d", "oracle_upper_bound")

def page_miner() -> None:
    header("Miner strategy",
           "What the backtest says about when to sell mined alpha.")
    sb = d["selling"]
    if not sb:
        st.info("Run `alphacast backtest-selling`.")
    else:
        recv, vs = sb["tao_received"], sb["vs_sell_daily_pct"]
        real = {k: v for k, v in recv.items() if k not in ORACLES}
        best = max(real, key=real.get)
        tied = [k for k in real if real[best] / real[k] - 1 < 0.005]  # within 0.5% of the best: a tie
        names = [NAMES.get(k, k).lower() for k in tied]
        answer = (", ".join(names[:-1]) + " and " + names[-1] + " were tied (within 0.5%)"
                  if len(tied) > 1 else NAMES.get(best, best))
        st.markdown(
            '<div class="ac-callout"><div class="k">The question</div>'
            f'<p>A miner earns {sb["daily_alpha"]:,.0f} alpha a day. Over {sb["days"]} days '
            f'({sb["period"][0]} to {sb["period"][1]}), which selling rule turned it into the most TAO?</p>'
            f'<p class="muted">In this SN61 replay: <b>{answer}</b>. Holding lost '
            f'{abs(vs["hold_until_end"]):.0f}%, and timing sales with the forecasts did not beat selling daily. '
            f'Sales execute at the {sb.get("execution", "pool snapshot of the signal")}; the oracle is a '
            'hindsight rule, not an upper bound.'
            '</p></div>', unsafe_allow_html=True)
        grid([card(NAMES.get(k, k), f"{v:,.0f} τ", pill(vs[k]) if k != "sell_daily" else
                   '<span class="ac-pill flat">baseline</span>', "TAO received")
              for k, v in recv.items()])
        with st.container(border=True, key="card-sell"):
            st.markdown("**TAO received compared with selling every day**")
            relabeled = {**sb, "vs_sell_daily_pct": {(k if k == "sell_daily" else NAMES.get(k, k)): v
                                                     for k, v in vs.items()}}
            show(charts.selling(relabeled, title=None))
        with st.expander("Raw backtest output"):
            st.json(sb)

# ------------------------------------------------------------------ analyst
def passage(psg: dict, key: str) -> None:
    """One retrieved passage as a card; markdown headings become bold lines so they stay body-sized."""
    text = re.sub(r"^#+\s*(.+)$", r"**\1**", escape(psg["text"]).replace("$", "\\$"), flags=re.M)
    with st.container(border=True, key=key):
        st.markdown(f'<span class="ac-src">{escape(psg["source"])}</span>', unsafe_allow_html=True)
        st.markdown(text)


EXAMPLES = ["What happened to the alpha price in September 2026 and why?",
            "Which model performs best at the 7-day horizon?",
            "How did the emission gate affect SN61?",
            "Should a miner sell daily or hold?"]


def page_analyst() -> None:
    header("Ask the analyst",
           "Questions about SN61's market history, protocol changes or the models, answered from weekly "
           "market notes, the model report and the methodology, with sources.")
    if "chat" not in st.session_state:
        st.session_state.chat = []
    picked = st.pills("Try one of these", EXAMPLES, key="ask_example")
    typed = st.chat_input("Ask about SN61 prices, flows, regimes or models")
    q = typed or (picked if picked and picked != st.session_state.get("last_example") else None)
    if picked:
        st.session_state.last_example = picked
    if q:
        from alphacast.llm import rag

        with st.spinner("Searching the knowledge base..."):
            st.session_state.chat.append({"q": q, "res": rag.answer(s, q)})
    for ti, turn in enumerate(st.session_state.chat):
        with st.chat_message("user"):
            st.markdown(escape(turn["q"]))
        with st.chat_message("assistant"):
            res = turn["res"]
            if res.get("mode") == "generative":
                st.markdown(res["answer"])
                st.caption("Sources: " + ", ".join(res["sources"]))
            else:
                st.markdown("Here are the most relevant passages from the knowledge base:")
                passages = res.get("passages", [])
                for i, psg in enumerate(passages[:3]):
                    passage(psg, f"card-psg-{ti}-{i}")
                if len(passages) > 3:
                    with st.expander(f"{len(passages) - 3} more passages"):
                        for i, psg in enumerate(passages[3:], 3):
                            passage(psg, f"card-psg-{ti}-{i}")
                st.caption("Quoted passages. Set OPENAI_API_KEY in the app secrets for written answers.")

# ------------------------------------------------------------------ navigation + sidebar
ASSETS = Path(__file__).parent / "assets"
_sfx = "_light" if _mode == "light" else ""
st.logo(str(ASSETS / f"logo{_sfx}.svg"), size="large", link=REPO, icon_image=str(ASSETS / f"icon{_sfx}.svg"))
nav = st.navigation({
    "Forecast": [st.Page(page_outlook, title="7-day outlook", icon=":material/insights:", default=True),
                 st.Page(page_intraday, title="Next 24 hours", icon=":material/schedule:", url_path="next-24h")],
    "Research": [st.Page(page_history, title="Market history", icon=":material/show_chart:", url_path="history"),
                 st.Page(page_accuracy, title="Model accuracy", icon=":material/verified:", url_path="accuracy"),
                 st.Page(page_miner, title="Miner strategy", icon=":material/savings:", url_path="miner")],
    "Assistant": [st.Page(page_analyst, title="Ask the analyst", icon=":material/forum:", url_path="analyst")],
}, position="sidebar")

with st.sidebar:
    rows = ""
    if f1 is not None:
        c0, r7 = float(f1["last_close"].iloc[0]), f1.iloc[-1]
        rows = (f'<div class="row"><span>In 7 days</span>'
                f'<b>{tau(r7.median_price)} {pill(chg(r7.median_price, c0))}</b></div>'
                f'<div class="row"><span>80% range</span><b>{r7.q100:.5f} – {r7.q900:.5f}</b></div>'
                f'<div class="row"><span>Chance up</span><b>{r7.prob_up:.0%}</b></div>')
    last = float(f1["last_close"].iloc[0]) if f1 is not None else float(daily["close"].iloc[-1])
    st.markdown(
        f'<div class="ac-side"><div class="lbl">SN{s.netuid} alpha price</div><div class="v">{tau(last)}</div>'
        f'<div class="s">Data to {asof:%d %b %Y}, {asof:%H:%M} UTC</div>{rows}</div>'
        f'<div class="ac-side-links"><a href="{REPO}" target="_blank">Source code</a> · '
        f'<a href="{REPO}/blob/main/knowledge/methodology.md" target="_blank">Methodology</a></div>'
        '<div class="ac-side-note">Research project. Not financial advice.</div>', unsafe_allow_html=True)

nav.run()
