"""The web dashboard: its data bundle, the static-site export and the API routes that serve it."""

from __future__ import annotations

import json
import re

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
