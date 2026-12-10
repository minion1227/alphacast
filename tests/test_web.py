"""The web dashboard: its data bundle, the static-site export and the API routes that serve it."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alphacast.web import bundle
from alphacast.web.site import build_site


@pytest.fixture(scope="module")
def data() -> dict:
    return bundle.build()


def test_bundle_is_complete_and_strict_json(data):
    json.dumps(data, allow_nan=False)  # NaN/inf must have become null
    assert {"meta", "forecast", "metrics", "calibration", "daily", "regimes", "selling", "point"} <= set(data)
    levels = data["meta"]["levels"]
    f1 = data["forecast"]["1d"]
    assert [r["h"] for r in f1] == list(range(1, 8))
    for r in f1:
        assert len(r["q"]) == len(levels)
        assert r["q"] == sorted(r["q"])  # quantiles never cross
        assert r["q"][0] <= r["median"] <= r["q"][-1]
    assert len(data["daily"]["date"]) == len(data["daily"]["close"])
    assert data["meta"]["headline"] in {m["model"] for m in data["metrics"]}


def test_bundle_carries_the_chain_reads_for_the_live_price(data):
    chain = data["meta"]["chain"]
    assert chain["endpoints"] and all(u.startswith("https://") for u in chain["endpoints"])
    assert chain["blocks_per_day"] == 7200
    keys = chain["keys"]
    assert set(keys) == {"tao_in", "alpha_in", "moving", "volume", "time"}
    for k in keys.values():
        assert re.fullmatch(r"0x[0-9a-f]{64,}", k)  # storage keys are precomputed, the browser never hashes
    assert len(set(keys.values())) == len(keys)


def test_static_site_export(tmp_path):
    out = build_site(tmp_path / "site")
    for name in ("index.html", "app.js", "app.css", "charts.js", "live.js", "icon.svg", "data.json", "knowledge.json", ".nojekyll"):
        assert (out / name).exists(), name
    assert json.loads((out / "data.json").read_text(encoding="utf-8"))["meta"]["live"] is False
    kb = json.loads((out / "knowledge.json").read_text(encoding="utf-8"))
    assert kb and {"source", "text"} <= set(kb[0])


def test_api_serves_the_dashboard():
    from alphacast.api.main import app

    client = TestClient(app)
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/ui/"
    page = client.get("/ui/")
    assert page.status_code == 200 and "alphacast" in page.text
    assert client.get("/ui/data.json").json()["meta"]["live"] is True
    assert client.get("/ui/app.js").status_code == 200


TIME_JS = Path(__file__).resolve().parents[1] / "src" / "alphacast" / "web" / "static" / "time.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_a_target_label_never_calls_an_elapsed_target_ahead():
    """The dashboard labels a forecast target due, passed or scored from the clock (time.js): checked
    before, exactly at and after the target, as a 4h forecast issued at 14:58 for 17:10 would be read."""
    script = TIME_JS.read_text(encoding="utf-8") + """
    const T = Date.UTC(2026, 11, 10, 17, 10, 12), M = 60000, S = globalThis.ACTime.targetStatus;
    console.log(JSON.stringify([
      S(T, T - (2 * 60 + 12) * M, null), S(T, T - 30 * 1000, null), S(T, T, null), S(T, T + 5 * M, null),
      S(T, T + 5 * M, { in80: true }), S(T, T + 5 * M, { in80: false }), S(T, T + 5 * M, { in80: null }),
      S(T, T - 28 * 60 * M, null),
    ]));
    """
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", check=True).stdout)
    assert [o["kind"] for o in out] == ["due", "due", "passed", "passed", "scored", "scored", "passed", "due"]
    assert out[0]["text"] == "Due in 2h 12m"
    assert out[1]["text"] == "Due in <1m"
    assert out[2]["text"] == out[3]["text"] == "Target passed · awaiting observation"
    assert out[4]["text"].endswith("inside the 80% range") and out[5]["text"].endswith("outside the 80% range")
    assert out[7]["text"] == "Due in 1d 4h"


def test_the_dashboard_labels_targets_by_their_status_not_as_ahead():
    """No 'In N hours' / 'N days ahead' horizon labels, which stay wrong once the target has passed."""
    app = (TIME_JS.parent / "app.js").read_text(encoding="utf-8")
    assert "In ${4 * r.h} hours" not in app
    assert "statusEl(r, freq)" in app and "data-due" in app
    assert '<script src="time.js"></script>' in (TIME_JS.parent / "index.html").read_text(encoding="utf-8")


SNAP = Path(__file__).resolve().parents[1] / "snapshot"


def test_readiness_tracks_the_files_the_core_routes_need(settings, monkeypatch):
    """/health is liveness only; /ready is 503 until history, point and distribution forecasts all open,
    and every data route answers a missing file with 503, never 500."""
    from alphacast.api import main

    main.cache = main._Cache(None)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    client = TestClient(main.app)

    assert client.get("/health").status_code == 200  # the process is up, even with no data
    r = client.get("/ready")
    assert r.status_code == 503 and r.json()["status"] == "not ready" and len(r.json()["problems"]) == 3
    for path in ("/forecast", "/forecast/distribution", "/history?days=7", "/metrics/probabilistic"):
        assert client.get(path).status_code == 503, path

    # point forecasts and history present, the headline distribution artifact missing: still not ready
    shutil.copy(SNAP / "artifacts" / "forecasts.parquet", settings.artifacts_dir / "forecasts.parquet")
    shutil.copy(SNAP / "data" / "processed" / "silver_daily.parquet", settings.processed_dir / "silver_daily.parquet")
    main.cache = main._Cache(None)
    r = client.get("/ready")
    assert r.status_code == 503 and r.json()["problems"] == ["prob_forecast.parquet not found - run `alphacast train-prob`"]
    assert client.get("/history?days=7").status_code == 200 and len(client.get("/history?days=7").json()) == 7
    assert client.get("/forecast/distribution").status_code == 503

    for name in ("prob_forecast.parquet", "prob_summary.json"):
        shutil.copy(SNAP / "artifacts" / name, settings.artifacts_dir / name)
    r = client.get("/ready")
    assert r.status_code == 200 and r.json()["status"] == "ready"
    assert r.json()["obs_block"] and r.json()["issued"] and r.json()["obs_time"]

    (settings.artifacts_dir / "prob_forecast.parquet").write_bytes(b"not parquet")  # a corrupt file
    main.cache = main._Cache(None)
    assert client.get("/ready").status_code == 503 and client.get("/forecast/distribution").status_code == 503


def test_the_analyst_passages_never_show_undefined_numbers():
    """Every passage the analyst can show (the exported knowledge base) is free of nan / inf, and the model
    passages say which evaluation they come from."""
    passages = bundle.knowledge()
    bad = [p["source"] for p in passages if re.search(r"\bnan\b|\binf\b|Infinity|NaN", p["text"])]
    assert not bad, bad
    texts = {p["source"]: p["text"] for p in passages}
    if "model_report" in texts:
        assert texts["model_report"].startswith("Point forecasts · RMSE") and "reference model" in texts["model_report"]
    if "distribution_accuracy" in texts:
        assert texts["distribution_accuracy"].startswith("Forecast range · CRPS")
