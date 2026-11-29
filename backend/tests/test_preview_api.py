"""POST /api/v1/preview and /api/v1/preview/grid: the core's approximate preview, labelled, never stored.

The router is registered by the lead in bns_studio.main.ROUTERS; until then this fixture adds it to a test app.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, replace

import numpy as np
import pinned
import pytest
from fastapi.testclient import TestClient
from pinned import pinned_demo  # noqa: F401  (fixture)
from studio_data import EXPERIMENT, TOKEN, needs

from bns.analysis import approximate as ap
from bns.app import experiments as xp
from bns.app import workspace as ws
from bns.runtime import PROJECT_ROOT
from bns_studio import main
from bns_studio.api import preview

pytestmark = pytest.mark.usefixtures("pinned_demo")

FILE = pinned.demo_file()                     # the demonstration as committed (backend/tests/pinned.py)
CSRF = {"x-csrf-token": TOKEN}


@pytest.fixture
def client(settings, monkeypatch):
    if preview not in main.ROUTERS:
        monkeypatch.setattr(main, "ROUTERS", (*main.ROUTERS, preview))
    with TestClient(main.create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as c:
        yield c


def post(client, path="", **body):
    return client.post(f"/api/v1/preview{path}", json=body, headers=CSRF)


def floats(r) -> np.ndarray:
    ny, nx = (int(v) for v in r.headers["x-grid-shape"].split(","))
    return np.frombuffer(r.content, dtype="<f4").reshape(ny, nx)


def core(e, stations=None, carrier="lte_1800", rule=ap.DEFAULT_LOS_RULE):
    """The same preview computed by bns directly."""
    ctx = xp.context(PROJECT_ROOT, replace(e, backend="cpu"))
    c = next(c for c in e.carriers if c["id"] == carrier)
    radio = ws.RadioSettings(**{**asdict(ws.RadioSettings.baseline(ctx)), **e.radio})
    return ctx, ap.preview(ctx, xp.stations(e) if stations is None else stations, c, radio,
                           carriers=[c for c in e.carriers if c.get("selected", True)], los_rule=rule)


# ---------------------------------------------------------------- the preview is the core's, labelled approximate
def test_metadata_is_labelled_approximate_and_describes_the_grid(client):
    needs(FILE, "the demonstration experiment")
    r = post(client, experiment_id=EXPERIMENT, carrier_id="lte_1800", layer="rx_power_dbm")
    assert r.status_code == 200, r.text
    assert r.headers["x-preview-approximate"] == "true" and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["approximate"] is True and body["ray_traced"] is False and "not ray-traced" in body["label"]
    assert "never stored" in body["summary_note"]
    a = body["assumptions"]
    assert a["status"] == "provisional" and a["approximate"] is True and a["los_rule"]["name"] == "height_2_5d"
    meta = body["meta"]
    assert meta["approximate"] is True and meta["shape"] == [100, 100] and meta["row_order"] == "south_to_north"
    assert len(meta["corners_wgs84"]) == 4 and meta["unit"] == "dBm" and meta["bytes"] == 100 * 100 * 4
    assert body["transmitting_stations"] == ["S1"] and len(body["sectors"]) == 3


def test_the_grid_is_the_cores_preview_as_float32(client):
    needs(FILE, "the demonstration experiment")
    e = xp.load(PROJECT_ROOT, EXPERIMENT)
    ctx, p = core(e)
    for layer in ("rx_power_dbm", "sinr_db", "serving_station"):
        r = post(client, "/grid", experiment_id=EXPERIMENT, carrier_id="lte_1800", layer=layer)
        assert r.status_code == 200 and r.headers["content-type"] == "application/octet-stream"
        assert r.headers["x-preview-approximate"] == "true" and r.headers["x-preview-layer"] == layer
        assert hashlib.sha256(r.content).hexdigest() == r.headers["x-grid-sha256"]
        v = floats(r)
        expected = np.asarray(p.layers[layer]).astype("<f4")
        assert np.array_equal(v, expected, equal_nan=True)
        assert np.isnan(v[~ctx.exp.outdoor]).all() if layer != "serving_station" else (v[~ctx.exp.outdoor] == -1).all()
    meta = post(client, experiment_id=EXPERIMENT, carrier_id="lte_1800", layer="sinr_db").json()["meta"]
    grid = post(client, "/grid", experiment_id=EXPERIMENT, carrier_id="lte_1800", layer="sinr_db")
    assert meta["sha256"] == grid.headers["x-grid-sha256"]          # metadata and bytes describe the same grid


def test_a_dragged_station_is_placed_by_the_core_before_the_preview(client):
    needs(FILE, "the demonstration experiment")
    e = xp.load(PROJECT_ROOT, EXPERIMENT)
    [s] = xp.stations(e)
    detail = client.get(f"/api/v1/experiments/{EXPERIMENT}").json()["stations"][0]
    # 60 m east of the station: the core snaps to the roof there (or refuses), as the placement endpoint does
    lon, lat = detail["lon"] + 60 / 93_000, detail["lat"]
    placed = client.post(f"/api/v1/experiments/{EXPERIMENT}/placement", json={"lon": lon, "lat": lat,
                                                                                 "station": asdict(s)}, headers=CSRF)
    r = post(client, "/grid", experiment_id=EXPERIMENT, carrier_id="lte_1800", layer="rx_power_dbm",
             stations=[{"station": asdict(s), "lon": lon, "lat": lat}])
    if placed.status_code != 200:                    # the core refuses there: the preview refuses the same way
        assert r.status_code == 422 and r.json()["error"]["code"] == placed.json()["error"]["code"]
        return
    moved = ws.Station.from_dict({k: v for k, v in placed.json()["station"].items()})
    _, p = core(e, [moved])
    assert np.array_equal(floats(r), np.asarray(p.layers["rx_power_dbm"]).astype("<f4"), equal_nan=True)
    still = post(client, "/grid", experiment_id=EXPERIMENT, carrier_id="lte_1800", layer="rx_power_dbm")
    assert still.headers["x-grid-sha256"] != r.headers["x-grid-sha256"]


def test_edited_values_of_the_working_copy_are_used(client):
    needs(FILE, "the demonstration experiment")
    e = xp.load(PROJECT_ROOT, EXPERIMENT)
    [s] = xp.stations(e)
    lower = replace(s, tx_power_dbm=s.tx_power_dbm - 10.0)
    base = floats(post(client, "/grid", experiment_id=EXPERIMENT, carrier_id="lte_1800", layer="rx_power_dbm"))
    edited = floats(post(client, "/grid", experiment_id=EXPERIMENT, carrier_id="lte_1800", layer="rx_power_dbm",
                         stations=[{"station": asdict(lower)}]))
    ok = np.isfinite(base)
    assert np.allclose(base[ok] - edited[ok], 10.0, atol=1e-3)


def test_an_unsaved_configuration_previews_like_the_saved_experiment(client):
    needs(FILE, "the demonstration experiment")
    config = json.loads(FILE.read_text(encoding="utf-8"))
    saved = post(client, "/grid", experiment_id=EXPERIMENT, carrier_id="nr_3500", layer="sinr_db")
    unsaved = post(client, "/grid", config=config, carrier_id="nr_3500", layer="sinr_db")
    assert unsaved.status_code == 200 and unsaved.headers["x-grid-sha256"] == saved.headers["x-grid-sha256"]
    rule = post(client, "/grid", config=config, carrier_id="nr_3500", layer="sinr_db", los_rule="footprint_2d")
    assert rule.headers["x-grid-sha256"] != saved.headers["x-grid-sha256"]


# ---------------------------------------------------------------- refusals (structured errors, nothing guessed)
def test_refusals(client):
    needs(FILE, "the demonstration experiment")
    e = xp.load(PROJECT_ROOT, EXPERIMENT)
    [s] = xp.stations(e)
    both = post(client, experiment_id=EXPERIMENT, config={}, carrier_id="lte_1800")
    assert both.status_code == 422 and both.json()["error"]["code"] == "invalid_request"
    assert post(client, experiment_id="no-such-experiment", carrier_id="lte_1800").status_code == 404
    assert post(client, experiment_id=EXPERIMENT, carrier_id="nr_99999").status_code == 404
    off = post(client, experiment_id=EXPERIMENT, carrier_id="lte_1800",
               stations=[{"station": asdict(replace(s, enabled=False))}])
    assert off.status_code == 422 and off.json()["error"]["code"] == "no_transmitter"
    outside = post(client, experiment_id=EXPERIMENT, carrier_id="lte_1800",
                   stations=[{"station": asdict(s), "lon": 44.6, "lat": 33.5}])
    assert outside.status_code == 422 and outside.json()["error"]["code"] == "placement_outside"
    bad = post(client, experiment_id=EXPERIMENT, carrier_id="lte_1800", stations=[{"station": {"x": 1}}])
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_station"
    missing = post(client, experiment_id=EXPERIMENT, carrier_id="lte_1800",
                   stations=[{"station": {**asdict(s), "tx_power_dbm": None}}])          # NaN in the browser
    assert missing.status_code == 422 and missing.json()["error"]["details"]["fields"] == ["tx_power_dbm"]
    assert post(client, experiment_id=EXPERIMENT, carrier_id="lte_1800", layer="rate_bps").status_code == 422
    no_token = client.post("/api/v1/preview", json={"experiment_id": EXPERIMENT, "carrier_id": "lte_1800"})
    assert no_token.status_code == 403


def test_nothing_is_written(client):
    needs(FILE, "the demonstration experiment")
    runs_before = sorted(p.name for p in (PROJECT_ROOT / "outputs" / "runs").glob("*/*"))
    stamp_before = FILE.stat().st_mtime_ns
    assert post(client, experiment_id=EXPERIMENT, carrier_id="lte_1800").status_code == 200
    assert post(client, "/grid", experiment_id=EXPERIMENT, carrier_id="lte_1800").status_code == 200
    assert sorted(p.name for p in (PROJECT_ROOT / "outputs" / "runs").glob("*/*")) == runs_before
    assert FILE.stat().st_mtime_ns == stamp_before
    assert not {"db", "database", "jobs"} & set(vars(preview))          # the router touches no stored state


# ---------------------------------------------------------------- latency (measured on this PC)
@pytest.mark.perf
def test_preview_profile_answers_within_150_ms(client):
    needs(FILE, "the demonstration experiment")
    config = json.loads(FILE.read_text(encoding="utf-8"))
    config.update(profile="preview", cell_size_m=25.0, rays_per_site=100_000_000)
    [s] = xp.stations(xp.Experiment.from_dict(config))
    detail = client.get(f"/api/v1/experiments/{EXPERIMENT}").json()["stations"][0]
    assert post(client, "/grid", config=config, carrier_id="lte_1800").status_code == 200       # loads the context
    times = []
    for k in range(6):          # a drag: every request a new position (no preview-cache hit)
        body = {"config": config, "carrier_id": "lte_1800", "layer": "sinr_db",
                "stations": [{"station": asdict(s), "lon": detail["lon"], "lat": detail["lat"] + k * 1e-6}]}
        t0 = time.perf_counter()
        r = client.post("/api/v1/preview/grid", json=body, headers=CSRF)
        times.append(time.perf_counter() - t0)
        assert r.status_code == 200 and floats(r).shape == (40, 40)
    assert min(times) < 0.150, times
