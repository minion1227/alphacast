"""End-to-end on SYNTHETIC data: build -> train -> selling backtest -> report -> RAG -> API."""

import pytest
from fastapi.testclient import TestClient

from alphacast import config
from alphacast.evaluation import selling
from alphacast.features import build
from alphacast.llm import evaluate, rag
from alphacast.models import pipeline
from alphacast.storage import warehouse
from alphacast.viz import report


@pytest.fixture()
def trained(settings, raw_data, tmp_path):
    build.build_all(settings)
    pipeline.run(settings, horizons=[1, 7], deep_learning=False)
    return settings


def test_end_to_end(trained, tmp_path, monkeypatch):
    s = trained
    # warehouse + SQL views
    lb = warehouse.read_sql(s, "SELECT * FROM v_model_leaderboard WHERE rmse_rank = 1")
    assert set(lb["horizon"]) == {1, 7}
    # first place is a regressor with a finite RMSE equal to the horizon's minimum, never an unscored classifier
    mm = warehouse.read_sql(s, "SELECT * FROM gold_model_metrics")
    best = mm[mm["kind"] == "regressor"].groupby("horizon")["rmse"].min()
    assert lb["rmse"].notna().all() and (lb.set_index("horizon")["rmse"] == best.reindex(lb["horizon"]).to_numpy()).all()
    assert not set(lb["model"]) & set(mm.loc[mm["kind"] == "classifier", "model"])
    cl = warehouse.read_sql(s, "SELECT * FROM v_classifier_leaderboard WHERE brier_rank = 1")
    assert set(cl["horizon"]) == {1, 7} and cl["brier"].notna().all()
    assert len(warehouse.read_sql(s, "SELECT * FROM v_latest_forecast")) == 2
    assert len(warehouse.read_sql(s, "SELECT * FROM v_monthly_summary")) >= 8
    assert (s.data_dir / "bi" / "fact_model_metrics.csv").exists()

    # selling backtest
    res = selling.run(s)
    assert res["tao_received"]["sign_oracle_7d"] >= res["tao_received"]["sell_weekly"] * 0.9
    rob = res["robustness"]
    assert {s["kind"] for s in rob["scenarios"]} == {"fee_pct", "daily_alpha", "delay_snapshots"}
    assert rob["start_dates"] and 0 <= rob["sell_daily_best_non_oracle"] <= rob["n_cases"]
    # a proportional fee scales every rule alike, so the ordering vs selling daily cannot change
    fees = [s["vs_sell_daily_pct"]["sell_weekly"] for s in rob["scenarios"] if s["kind"] == "fee_pct"]
    assert max(fees) - min(fees) < 1e-6
    assert selling.swap_alpha_for_tao(10, 100, 10_000) == pytest.approx(100 * 10 / 10_010)

    # static report
    html = report.render(s, tmp_path / "reports").read_text(encoding="utf-8")
    assert "Walk-forward leaderboard" in html

    # RAG (offline LSA embeddings) + retrieval evaluation
    assert rag.build_index(s) > 20
    out = rag.answer(s, "How is the alpha spot price computed after the swap v3 upgrade?")
    assert out["mode"] == "extractive" and any(src.startswith("dtao_pool_mechanics") for src in out["sources"])
    ev = evaluate.run(s)
    assert ev["recall@5"] >= 0.6

    # API
    monkeypatch.setattr(config, "get_settings", lambda: s)
    from alphacast.api import main

    monkeypatch.setattr(main, "get_settings", lambda: s)
    client = TestClient(main.app)
    assert client.get("/health").json()["status"] == "ok"
    fc = client.get("/forecast", params={"horizon": 7}).json()
    assert fc[0]["horizon"] == 7 and fc[0]["lo80"] <= fc[0]["pred_price"] <= fc[0]["hi80"]
    assert client.get("/forecast", params={"horizon": 99}).status_code == 404
    assert len(client.get("/history", params={"days": 30}).json()) == 30
    assert client.post("/ask", json={"question": "When did the first TAO halving happen?"}).status_code == 200


def test_a_selling_rule_is_valued_every_day_not_only_at_the_end():
    """The value curve adds the alpha still held, priced into that day's pool: a holding rule is worth its
    inventory along the way, and on the last day, when every rule has sold, value equals TAO received."""
    import numpy as np
    import pandas as pd

    n = 10
    days = pd.DataFrame({"date": pd.date_range("2026-01-01", periods=n, freq="D", tz="UTC"),
                         "tao_x": np.linspace(1000, 1200, n), "alpha_x": np.full(n, 250_000.0)})
    for mode in ("daily", "weekly", "hold"):
        tao, received, sales, value = selling.simulate(days, None, 100.0, 7, 0.0, mode, fee_pct=0.5)
        assert len(value) == n and value.iloc[-1] == pytest.approx(received.iloc[-1]) == pytest.approx(tao)
        assert (value >= received - 1e-12).all()
    _, rec, _, val = selling.simulate(days, None, 100.0, 7, 0.0, "hold")
    assert rec.iloc[0] == 0 and val.iloc[0] == pytest.approx(selling.swap_alpha_for_tao(100.0, 1000.0, 250_000.0))
