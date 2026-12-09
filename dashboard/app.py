"""Streamlit dashboard: `streamlit run dashboard/app.py`."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from alphacast.config import get_settings, load_regimes
from alphacast.storage import snapshot
from alphacast.viz import charts

st.set_page_config(page_title="alphacast", layout="wide")
# a local pipeline run if there is one, else the committed snapshot (hosted deploys run from a fresh clone)
s, from_snapshot = snapshot.resolve(get_settings())
a, p = s.artifacts_dir, s.processed_dir
ARTIFACTS = ["model_metrics", "forecasts", "feature_importance", "oof_predictions",
             "prob_forecast", "prob_metrics", "prob_calibration"]


@st.cache_data(ttl=600)
def load():
    out = {"daily": pd.read_parquet(p / "silver_daily.parquet")}
    for name in ARTIFACTS:
        f = a / f"{name}.parquet"
        out[name] = pd.read_parquet(f) if f.exists() else None
    sb = a / "selling_backtest.json"
    out["selling"] = json.loads(sb.read_text()) if sb.exists() else None
    return out


def pct(x: float, base: float) -> str:
    return f"{100 * (x / base - 1):+.1f}%"


d = load()
daily = d["daily"]
st.title(f"Bittensor SN{s.netuid} alpha price forecaster")
st.caption("On-chain pool data · distribution forecasts (GARCH, quantile ML, Chronos-3) + stacked point models · "
           "not financial advice")
if from_snapshot:
    st.info(f"Showing the published snapshot (data to {daily['date'].max():%Y-%m-%d}). "
            "Run `alphacast pipeline` then `alphacast snapshot` to refresh it.")

tab_fc, tab_4h, tab_hist, tab_models, tab_bt, tab_ask = st.tabs(
    ["Forecast", "4-hour outlook", "History", "Models", "Backtest", "Ask the analyst"])

with tab_fc:
    pfc, pm = d["prob_forecast"], d["prob_metrics"]
    if pfc is None:
        st.warning("Run `alphacast train-prob` first.")
    else:
        f = pfc[pfc["freq"] == "1d"].sort_values("horizon")
        st.markdown("**Expected price range.** Each column gives the median and the range the price should land in "
                    "with 80% probability. These ranges were backtested day by day without look-ahead.")
        cols = st.columns(len(f) + 1)
        cols[0].metric("Last price (TAO)", f"{f['last_close'].iloc[0]:.6f}")
        cols[0].caption(f"as of {pd.Timestamp(f['asof'].iloc[0]):%Y-%m-%d %H:%M} UTC")
        for c, r in zip(cols[1:], f.itertuples(), strict=True):
            c.metric(f"+{r.horizon}d · {pd.Timestamp(r.target_time):%b %d}", f"{r.median_price:.6f}",
                     pct(r.median_price, r.last_close), delta_color="off")
            c.caption(f"80%: {r.q100:.5f}–{r.q900:.5f}  \nP(up) {r.prob_up:.0%} · P(−10%) {r.prob_down_10pct:.0%}")
        lookback = st.slider("History shown (days)", 30, 365, 60)
        st.plotly_chart(charts.distribution_fan(daily, pfc, lookback), width="stretch")
        if pm is not None:
            sk = pm[(pm["freq"] == "1d") & (pm["model"] == "combo_crps")].sort_values("horizon")
            st.markdown("**How accurate these ranges have been** (out of sample, Sep 2025 – Dec 2026):")
            st.dataframe(pd.DataFrame({
                "horizon (days)": sk["horizon"],
                "80% range held": (sk["coverage80"] * 100).round(1).astype(str) + "%",
                "95% range held": (sk["coverage95"] * 100).round(1).astype(str) + "%",
                "avg 80% width": sk["width80_pct"].round(1).astype(str) + "%",
                "median error": sk["median_mape_pct"].round(2).astype(str) + "%",
                "CRPS skill vs random walk": (sk["crps_skill_vs_rw"] * 100).round(1).astype(str) + "%",
                "DM p-value": sk["dm_pvalue_crps"].round(3),
            }), hide_index=True, width="stretch")
        with st.expander("Full quantile table (price, TAO per alpha)"):
            qc = [c for c in f.columns if c.startswith("q")]
            st.dataframe(f.set_index("horizon")[["target_time", *qc]], width="stretch")
        fc = d["forecasts"]
        if fc is not None:
            with st.expander("Point-forecast stack (original model set)"):
                st.plotly_chart(charts.forecast_fan(daily, fc, lookback), width="stretch")
                st.plotly_chart(charts.stack_weights(fc), width="stretch")

with tab_4h:
    pfc, pm = d["prob_forecast"], d["prob_metrics"]
    if pfc is None or (pfc["freq"] == "4h").sum() == 0:
        st.info("Run `alphacast train-prob --intraday`.")
    else:
        f = pfc[pfc["freq"] == "4h"].sort_values("horizon")
        cols = st.columns(len(f) + 1)
        cols[0].metric("Last price (TAO)", f"{f['last_close'].iloc[0]:.6f}")
        cols[0].caption(f"as of {pd.Timestamp(f['asof'].iloc[0]):%Y-%m-%d %H:%M} UTC")
        for c, r in zip(cols[1:], f.itertuples(), strict=True):
            c.metric(f"+{4 * r.horizon}h", f"{r.median_price:.6f}", pct(r.median_price, r.last_close),
                     delta_color="off")
            c.caption(f"80%: {r.q100:.5f}–{r.q900:.5f} · P(up) {r.prob_up:.0%}")
        if pm is not None:
            st.plotly_chart(charts.crps_skill(pm, "4h"), width="stretch")
            st.dataframe(pm[pm["freq"] == "4h"].round(4), hide_index=True, width="stretch")

with tab_hist:
    st.plotly_chart(charts.price_history(daily, load_regimes()), width="stretch")
    st.plotly_chart(charts.net_flow(daily), width="stretch")
    if (fig := charts.rank_gate(daily)) is not None:
        st.plotly_chart(fig, width="stretch")
    with st.expander("Daily table"):
        st.dataframe(daily.iloc[::-1], width="stretch")

with tab_models:
    pm, pc = d["prob_metrics"], d["prob_calibration"]
    if pm is not None:
        st.subheader("Distribution models (CRPS)")
        st.plotly_chart(charts.crps_skill(pm, "1d"), width="stretch")
        hc = st.selectbox("Calibration horizon (days)", sorted(pm.loc[pm["freq"] == "1d", "horizon"].unique()))
        st.plotly_chart(charts.calibration(pc, "1d", hc), width="stretch")
        st.dataframe(pm[pm["freq"] == "1d"].round(4), hide_index=True, width="stretch")
        st.subheader("Point models (original stack)")
    m = d["model_metrics"]
    if m is not None:
        st.plotly_chart(charts.leaderboard(m), width="stretch")
        st.dataframe(m, width="stretch")
        h = st.selectbox("Feature importance horizon", sorted(m["horizon"].unique()))
        st.plotly_chart(charts.feature_importance(d["feature_importance"], h), width="stretch")
        oof = d["oof_predictions"]
        model = st.selectbox("Out-of-sample predictions for", sorted(oof["model"].unique()),
                             index=sorted(oof["model"].unique()).index("stack_nnls"))
        sub = oof[(oof["model"] == model) & (oof["horizon"] == h)].set_index("date")[["y_true", "y_pred"]]
        st.line_chart(sub)

with tab_bt:
    if d["selling"]:
        st.plotly_chart(charts.selling(d["selling"]), width="stretch")
        st.json(d["selling"])
    else:
        st.info("Run `alphacast backtest-selling`.")

with tab_ask:
    q = st.text_input("Question", "What happened to the alpha price in September 2026 and why?")
    if st.button("Ask") and q:
        from alphacast.llm import rag

        with st.spinner("retrieving..."):
            res = rag.answer(s, q)
        st.markdown(res["answer"])
        st.caption("Sources: " + ", ".join(res["sources"]))
