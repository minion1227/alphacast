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
    assert r.status_code == 503 and r.json()["status"] == "not ready" and len(r.json()["problems"]) == 4
    for path in ("/forecast", "/forecast/distribution", "/history?days=7", "/metrics/probabilistic"):
        assert client.get(path).status_code == 503, path

    # point forecasts and history present, the headline distribution artifact missing: still not ready
    shutil.copy(SNAP / "artifacts" / "forecasts.parquet", settings.artifacts_dir / "forecasts.parquet")
    shutil.copy(SNAP / "data" / "processed" / "silver_daily.parquet", settings.processed_dir / "silver_daily.parquet")
    main.cache = main._Cache(None)
    r = client.get("/ready")
    assert r.status_code == 503 and r.json()["problems"] == [
        "prob_forecast.parquet not found - run `alphacast train-prob`",
        "prob_summary.json not found - rerun `alphacast train-prob`"]
    assert client.get("/history?days=7").status_code == 200 and len(client.get("/history?days=7").json()) == 7
    assert client.get("/forecast/distribution").status_code == 503

    # every Parquet file present but the forecast summary missing: a 200 here would look healthy with no timestamps
    shutil.copy(SNAP / "artifacts" / "prob_forecast.parquet", settings.artifacts_dir / "prob_forecast.parquet")
    r = client.get("/ready")
    assert r.status_code == 503 and r.json()["status"] == "not ready"
    assert r.json()["problems"] == ["prob_summary.json not found - rerun `alphacast train-prob`"]
    assert r.json()["checks"]["forecast_summary"] == {"file": "prob_summary.json", "ok": False, "field": None,
                                                      "error": "not found", "fix": "rerun `alphacast train-prob`"}
    assert "obs_time" not in r.json() and "issued" not in r.json()

    # a malformed summary is a structured 503, not a 500
    summary = settings.artifacts_dir / "prob_summary.json"
    summary.write_text('{"obs_time": "2026-12-09 21:10', encoding="utf-8")
    r = client.get("/ready")
    assert r.status_code == 503 and r.json()["checks"]["forecast_summary"]["error"] == "not valid JSON (JSONDecodeError)"
    assert client.get("/health").status_code == 200  # liveness does not depend on the artifacts

    # readable JSON but an unusable field: the problem names the field
    good = json.loads((SNAP / "artifacts" / "prob_summary.json").read_text())
    for change, field, error in ((lambda d: d.pop("issued"), "issued", "missing"),
                                 (lambda d: d.update(obs_time="yesterday-ish"), "obs_time", "not a timestamp: 'yesterday-ish'"),
                                 (lambda d: d.update(issued="2020-01-01T00:00:00Z"), "issued", "earlier than obs_time")):
        d = dict(good)
        change(d)
        summary.write_text(json.dumps(d), encoding="utf-8")
        r = client.get("/ready")
        assert r.status_code == 503, field
        assert r.json()["checks"]["forecast_summary"] == {"file": "prob_summary.json", "ok": False, "field": field,
                                                                 "error": error, "fix": "rerun `alphacast train-prob`"}
        assert r.json()["problems"] == [f"prob_summary.json field {field} {error} - rerun `alphacast train-prob`"]

    shutil.copy(SNAP / "artifacts" / "prob_summary.json", summary)
    r = client.get("/ready")
    assert r.status_code == 200 and r.json()["status"] == "ready" and r.json()["checks"]["forecast_summary"]["ok"]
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


REPLAY_JS = TIME_JS.parent / "replay.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_a_replay_shows_what_was_known_then_the_path_and_an_honest_verdict():
    """replay.js: a backtest origin becomes history up to the origin, the fan, the path after it and the
    verdict at the last horizon; origins without every outcome are not offered; a published forecast too."""
    script = REPLAY_JS.read_text(encoding="utf-8") + r"""
    const RP = globalThis.ACReplay, off = (21 * 60 + 10) * 60000, lv = [0.025, 0.1, 0.5, 0.9, 0.975];
    const fan = (c) => [0.8 * c, 0.9 * c, c, 1.1 * c, 1.2 * c];
    const R = { levels: lv, h: [1, 2, 3], t: ["2026-01-01", "2026-01-02", "2026-01-03"], c: [1, 2, 3],
      q: [[fan(1), fan(1), fan(1)], [fan(2), fan(2), fan(2)], [fan(3), fan(3), fan(3)]],
      y: [[1.05, 1.5, 1.0], [2, 2, null], [3, 3, 0.5 * 3]] };
    const daily = { date: ["2025-12-30", "2025-12-31", "2026-01-01", "2026-01-02", "2026-01-03"], close: [0.9, 0.95, 1, 2, 3] };
    const ctx = { daily, closeOff: off, levels: lv };
    const a = RP.fromBacktest(R, 0, "1d", ctx), c = RP.fromBacktest(R, 2, "1d", ctx);
    const p = RP.fromPublished({ freq: "1d", horizon: 1, obs_time: "2026-01-02 21:10:00+00:00", target_obs_time: "2026-01-03 21:10:00+00:00",
      issued: "2026-01-03T00:30:00Z", last_close: 2, q100: 1.8, q500: 2, q900: 2.2, realised_price: 3 }, ctx);
    console.log(JSON.stringify({ completed: RP.completed(R), t0: a.t0, hist: a.hist, fanx: a.fan.x.length, path: a.path,
      va: a.verdict, vc: c.verdict, up1: RP.upTo(a, 1).x.length, vp: p.verdict, phist: p.hist.x, ppath: p.path, kind: [a.kind, p.kind] }));
    """
    o = json.loads(subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", check=True).stdout)
    day, off = 86400000, (21 * 60 + 10) * 60000
    t0 = 1767225600000 + off  # 2026-01-01 21:10 UTC: the close the forecast is built on
    assert o["completed"] == [0, 2]  # origin 1 still waits for its 3-day outcome
    assert o["t0"] == t0 and o["hist"]["x"][-1] == t0 and o["hist"]["y"] == [0.9, 0.95, 1]  # nothing after the origin
    assert o["fanx"] == 4 and o["path"]["x"] == [t0 + k * day for k in range(4)] and o["path"]["y"] == [1, 1.05, 1.5, 1.0]
    assert o["va"] == {"inside": True, "side": "inside", "miss": 0, "hits": 2, "n": 3}  # a miss at day 2 along the way
    assert o["vc"]["side"] == "below" and round(o["vc"]["miss"], 1) == 44.4  # 1.5 vs the range's floor 2.7
    assert o["up1"] == 2
    assert o["kind"] == ["bt", "pub"] and o["vp"]["side"] == "above" and o["vp"]["n"] == 1
    assert o["phist"][-1] == t0 + day and o["ppath"]["y"] == [2, 3]


def test_the_bundle_carries_backtest_replays(data):
    rp = data.get("replay")
    assert rp and {"1d", "4h"} <= set(rp)
    for fq in ("1d", "4h"):
        r = rp[fq]
        assert len(r["t"]) == len(r["c"]) == len(r["q"]) == len(r["y"]) > 0
        assert all(q is None or q == sorted(q) for row in r["q"] for q in row)
        assert any(all(v is not None for v in ys) for ys in r["y"])  # at least one completed forecast to replay
    assert '<script src="replay.js"></script>' in (TIME_JS.parent / "index.html").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_the_live_price_skips_a_node_that_lags_behind_the_chain():
    """live.js: a node serving an hours-old head is treated as down and the next node answers; a head older
    than the block already shown is never taken; if every node lags, the page says Delayed, not Live."""
    script = (TIME_JS.parent / "live.js").read_text(encoding="utf-8")
    script = """
    globalThis.window = globalThis;
    globalThis.document = { hidden: false, addEventListener() {} };
    const le = (v, bytes) => "0x" + Array.from({ length: bytes }, (_, i) => ((BigInt(v) >> BigInt(8 * i)) & 255n).toString(16).padStart(2, "0")).join("");
    const NOW = Date.now(), nodes = { "https://lag.example": { n: 1000, t: NOW - 4 * 3600e3 }, "https://ok.example": { n: 3000, t: NOW - 5e3 } };
    globalThis.fetch = async (url, opt) => {
      const nd = nodes[url], body = JSON.parse(opt.body);
      const out = (Array.isArray(body) ? body : [body]).map((c) => ({ id: c.id, jsonrpc: "2.0", result: c.method === "chain_getHeader"
        ? { number: "0x" + nd.n.toString(16) }
        : c.method === "state_queryStorageAt" ? [{ changes: [["kt", le(5e12, 8)], ["ka", le(1e15, 8)], ["kti", le(nd.t, 8)]] }] : "0xhash" }));
      return { ok: true, json: async () => (Array.isArray(body) ? out : out[0]) };
    };
    """ + script + """
    const L = window.ACLive, cfg = { endpoints: ["https://lag.example", "https://ok.example"], blocks_per_day: 7200, refresh_s: 3600,
      keys: { tao_in: "kt", alpha_in: "ka", moving: "km", volume: "kv", time: "kti" } };
    (async () => {
      const rec = [];
      L.start(cfg); await new Promise((r) => setTimeout(r, 50));
      rec.push([L.status, L.state && L.state.block]);
      nodes["https://ok.example"].n = 2990;  // the good node now serves an older head than the one shown
      await L.refresh(); rec.push([L.status, L.state.block]);
      nodes["https://ok.example"] = { n: 3001, t: NOW - 3 * 3600e3 };  // every node lags
      await L.refresh(); rec.push([L.status, L.state.block, L.error]);
      console.log(JSON.stringify(rec)); process.exit(0);
    })();
    """
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", check=True).stdout)
    assert out[0] == ["live", 3000]  # the lagging node was skipped
    assert out[1][1] == 3000 and out[1][0] == "stale"  # an older head is not taken
    assert out[2][:2] == ["stale", 3000] and "behind" in out[2][2]  # shown as Delayed, with the reason
