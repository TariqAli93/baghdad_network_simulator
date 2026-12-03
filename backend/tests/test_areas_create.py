"""Creating a study area in the studio: proposal (live validation), the enclosing rectangle, and the append to
configs/study_area.yaml of a TEMPORARY repository root (backup first, verified, restored on failure)."""

from __future__ import annotations

import json
import math

import pytest
import yaml
from area_tree import TINY_CENTRE, H, tiny_area_body
from sqlalchemy import select

from bns.geospatial.study_area import load_area_configs, local_transformer
from bns_studio.database import models as m
from bns_studio.services import areas as svc

P = "/api/v1/study-areas"


def config(root):
    """The file a new study area is written to: the workspace's user-area file (never configs/, Task 06)."""
    path = svc.config_path(root)
    return path.read_bytes() if path.is_file() else b""


def research(root):
    return (root / "configs" / "study_area.yaml").read_bytes()


def square_ring(lon, lat, w, h):
    t = local_transformer(lat, lon)
    pts = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2), (-w / 2, -h / 2)]
    a, b = t.transform([p[0] for p in pts], [p[1] for p in pts], direction="INVERSE")
    return [[float(x), float(y)] for x, y in zip(a, b, strict=True)]


# ------------------------------------------------------------------ proposal (writes nothing)
def test_a_numeric_rectangle_is_the_core_rectangle_as_entered(studio, area_root):
    before = config(area_root)
    r = studio.post(f"{P}/proposal", json=tiny_area_body("new_area"), headers=H)
    body = r.json()
    assert r.status_code == 200, body
    assert body["valid"] and body["errors"] == []
    rect = body["rectangle"]
    assert (rect["center_lon"], rect["center_lat"]) == TINY_CENTRE
    assert (rect["width_m"], rect["height_m"]) == (600.0, 500.0) and rect["area_km2"] == pytest.approx(0.3)
    assert body["receiver_box"]["coordinates"][0][0] == body["receiver_box"]["coordinates"][0][-1]
    assert config(area_root) == before


def test_a_circle_becomes_its_2r_square_and_a_rotated_square_its_a_sqrt2_square(studio):
    lon, lat = TINY_CENTRE
    circle = studio.post(f"{P}/proposal", json={"shape": {"kind": "circle", "center": [lon, lat], "radius_m": 400},
                                                "margin_m": 150}, headers=H).json()
    assert (circle["rectangle"]["width_m"], circle["rectangle"]["height_m"]) == (800.0, 800.0)
    assert circle["kind"] == "circle" and len(circle["outline"]["coordinates"][0]) == 65
    t = local_transformer(lat, lon)
    half = 500 / math.sqrt(2)
    pts = [(half, 0), (0, half), (-half, 0), (0, -half), (half, 0)]
    a, b = t.transform([p[0] for p in pts], [p[1] for p in pts], direction="INVERSE")
    ring = [[float(x), float(y)] for x, y in zip(a, b, strict=True)]
    rotated = studio.post(f"{P}/proposal", json={"shape": {"type": "Polygon", "coordinates": [ring]}},
                          headers=H).json()
    assert rotated["rectangle"]["width_m"] == pytest.approx(500 * math.sqrt(2), abs=0.11)
    assert rotated["outline_area_m2"] == pytest.approx(250_000, rel=0.01)       # measured in UTM by geometry.py


@pytest.mark.parametrize(("change", "code"), [
    ({"name": "tahrir_bab_al_sharqi_v2"}, "name_taken"),
    ({"name": "Bad-Name"}, "name_invalid"),
    ({"name": "builds"}, "name_reserved"),
    ({"margin_m": -5}, "margin_invalid"),
    ({"shape": {"kind": "rectangle", "center": [44.4, 86.0], "width_m": 500, "height_m": 500}}, "outside_projection"),
])
def test_refusals_are_listed_with_their_codes(studio, change, code):
    body = studio.post(f"{P}/proposal", json={**tiny_area_body("new_area"), **change}, headers=H).json()
    assert not body["valid"] and code in [e["code"] for e in body["errors"]], body["errors"]


def test_a_self_intersecting_outline_is_refused_with_the_reason(studio):
    lon, lat = TINY_CENTRE
    d = 0.003
    bow = [[lon - d, lat - d], [lon + d, lat + d], [lon + d, lat - d], [lon - d, lat + d], [lon - d, lat - d]]
    body = studio.post(f"{P}/proposal", json={"shape": {"type": "Polygon", "coordinates": [bow]}}, headers=H).json()
    invalid = [e for e in body["errors"] if e["code"] == "invalid_geometry"]
    assert invalid and "intersection" in (invalid[0]["details"].get("reason") or "").lower()


def test_warnings_overlap_size_and_margin(studio):
    # the configured study district's centre, 1.2 km square: overlaps three configured areas, larger than measured
    body = studio.post(f"{P}/proposal", json={"shape": {"kind": "rectangle", "center": [44.4085, 33.3280],
                                                         "width_m": 1200, "height_m": 1200}, "margin_m": 100},
                       headers=H).json()
    assert body["valid"]
    codes = [w["code"] for w in body["warnings"]]
    assert "larger_than_measured" in codes and "margin_small" in codes
    overlaps = {w["details"]["area"]: w["details"] for w in body["warnings"] if w["code"] == "overlaps_area"}
    assert {"tahrir_bab_al_sharqi", "tahrir_bab_al_sharqi_v2", "tahrir_bab_al_sharqi_study"} <= set(overlaps)
    assert overlaps["tahrir_bab_al_sharqi_v2"]["overlap_km2"] == pytest.approx(1.0, rel=1e-3)


def test_a_small_drawn_outline_warns_that_the_whole_rectangle_is_simulated(studio):
    lon, lat = TINY_CENTRE
    d = 0.004
    corner_cut = [[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat], [lon, lat + d], [lon - d, lat + d],
                  [lon - d, lat - d]]                                            # covers 7/8 of its rectangle
    body = studio.post(f"{P}/proposal", json={"shape": {"type": "Polygon", "coordinates": [corner_cut]}},
                       headers=H).json()
    assert "outline_much_smaller" not in [w["code"] for w in body["warnings"]]
    thin = [[lon - d, lat - d], [lon - d + 0.0005, lat - d], [lon + d, lat + d], [lon + d - 0.0005, lat + d],
            [lon - d, lat - d]]                                                  # a diagonal band
    body = studio.post(f"{P}/proposal", json={"shape": {"type": "Polygon", "coordinates": [thin]}}, headers=H).json()
    assert "outline_much_smaller" in [w["code"] for w in body["warnings"]]


# ------------------------------------------------------------------ creation
def test_creating_appends_the_area_and_keeps_every_earlier_entry_and_comment(studio, area_root):
    tracked = research(area_root)
    assert studio.post(P, json={**tiny_area_body("first_area"), "shape": {**tiny_area_body("x")["shape"], "center": [
        TINY_CENTRE[0] + 0.03, TINY_CENTRE[1]]}}, headers=H).status_code == 201       # the user file starts here
    before = config(area_root)
    r = studio.post(P, json=tiny_area_body("drawn_area"), headers=H)
    out = r.json()
    assert r.status_code == 201, out
    after = config(area_root)
    old, new = yaml.safe_load(before), yaml.safe_load(after)
    assert {k: v for k, v in new["areas"].items() if k != "drawn_area"} == old["areas"]
    assert research(area_root) == tracked                     # the tracked research configuration is never written
    entry = new["areas"]["drawn_area"]
    assert entry["role"] == "provisional study area" and entry["approved"] is False
    assert entry["snapshot"] == "drawn_area" and entry["receiver_area_m"] == [600.0, 500.0]
    assert entry["center"] == {"lat": TINY_CENTRE[1], "lon": TINY_CENTRE[0]} and entry["margin_m"] == 150.0
    assert entry["description"].startswith("Created in the studio on ") and entry["description"].endswith("test area")
    # comments and every original line survive, in order (the block is inserted, nothing rewritten)
    old_lines = before.decode().splitlines()
    new_lines = after.decode().splitlines()
    it = iter(new_lines)
    assert all(any(line == n for n in it) for line in old_lines)
    assert sum(1 for ln in new_lines if ln.lstrip().startswith("#")) == sum(
        1 for ln in old_lines if ln.lstrip().startswith("#")) + 1
    assert ("\r\n" in after.decode()) == ("\r\n" in before.decode())
    # the core loads it unchanged for the CLI scripts
    area = load_area_configs(area_root)["drawn_area"]
    assert (area.receiver_size_m, area.margin_m, area.snapshot) == ((600.0, 500.0), 150.0, "drawn_area")
    # backup of the previous file, the outline record, the API's view
    backup = area_root / out["config"]["backup"]
    assert backup.read_bytes() == before and backup.parent == svc.studio_dir(area_root) / "backups"
    record = json.loads((svc.studio_dir(area_root) / "areas" / "drawn_area.json").read_text(encoding="utf-8"))
    assert record["rectangle"]["width_m"] == 600.0 and record["config"]["sha256_after"]
    listed = next(a for a in studio.get(P).json() if a["name"] == "drawn_area")
    assert listed["created_in_studio"] and listed["drawn_outline"]["coordinates"]
    assert listed["variants"] == [] and listed["snapshot_present"] is False
    assert out["area"]["name"] == "drawn_area"


def test_creation_is_published_and_audited(studio):
    assert studio.post(P, json=tiny_area_body("audited_area"), headers=H).status_code == 201
    db = studio.app.state.db
    with db.session() as s:
        e = s.scalar(select(m.Event).where(m.Event.topic == "dataset", m.Event.type == "dataset.area.created"))
        a = s.scalar(select(m.AuditLog).where(m.AuditLog.entity_id == "audited_area"))
    assert e.entity_id == "audited_area" and a.action == "create"


def test_an_existing_name_is_refused_and_nothing_changes(studio, area_root):
    assert studio.post(P, json=tiny_area_body("once_only"), headers=H).status_code == 201
    before = config(area_root)
    r = studio.post(P, json=tiny_area_body("once_only"), headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "area_refused"
    assert "name_taken" in [e["code"] for e in r.json()["error"]["details"]["proposal"]["errors"]]
    assert config(area_root) == before
    r = studio.post(P, json=tiny_area_body("tahrir_bab_al_sharqi_v2"), headers=H)
    assert r.status_code == 409 and config(area_root) == before


def test_a_failed_verification_writes_nothing(studio, area_root, monkeypatch):
    before = config(area_root)

    def broken(*_args, **_kw):
        raise ValueError("simulated read-back difference")

    monkeypatch.setattr(svc, "verify_text", broken)
    r = studio.post(P, json=tiny_area_body("never_written"), headers=H)
    assert r.status_code == 500 and r.json()["error"]["code"] == "config_write_failed"
    assert "simulated" in r.json()["error"]["details"]["reason"]
    assert config(area_root) == before
    assert not (svc.studio_dir(area_root) / "backups").exists()
    assert not (svc.studio_dir(area_root) / "areas" / "never_written.json").exists()


def test_a_drawn_polygon_is_saved_as_its_enclosing_rectangle(studio, area_root):
    lon, lat = TINY_CENTRE
    ring = square_ring(lon, lat, 700.0, 400.0)
    r = studio.post(P, json={"name": "drawn_polygon", "shape": {"type": "Polygon", "coordinates": [ring]},
                             "margin_m": 150}, headers=H)
    assert r.status_code == 201, r.json()
    area = load_area_configs(area_root)["drawn_polygon"]
    # four corners joined by straight lines in degrees: the edges along parallels bow a few mm, rounded up to 0.1 m
    assert area.receiver_size_m[0] == pytest.approx(700.0, abs=0.11)
    assert area.receiver_size_m[1] == pytest.approx(400.0, abs=0.11)
    assert area.center_lat == pytest.approx(lat, abs=1e-7) and area.center_lon == pytest.approx(lon, abs=1e-7)


def test_writes_need_the_session_token(studio, area_root):
    before = config(area_root)
    assert studio.post(P, json=tiny_area_body("no_token")).status_code == 403
    assert studio.post(f"{P}/proposal", json=tiny_area_body("no_token")).status_code == 403
    assert config(area_root) == before


def test_the_entry_text_reads_back_for_any_description():
    from bns.geospatial.area_outline import LocalRectangle

    text = "areas:\n  a:\n    role: x\n\n# trailing comment\nheight_policy:\n  k: 1\n"
    for description in ['quotes " and \\ backslash', "عربي: منطقة الدراسة", "colon: and # hash", "tab\there"]:
        block = svc.entry_text("new_one", LocalRectangle(33.3, 44.4, 600.0, 500.0), 150.0, description,
                               "2026-11-28T00:00:00Z", "polygon", "\n")
        new = yaml.safe_load(svc.insert_entry(text, block, "\n"))
        assert new["areas"]["new_one"]["description"] == description
        assert list(new) == ["areas", "height_policy"] and new["height_policy"] == {"k": 1}


# ------------------------------------------------------------------ review fixes: text, order, names, locking
@pytest.mark.parametrize("bad", ["DEL \x7f here", "NEL \x85 here", "C1 \x9f", "NUL \x00", "tab\there",
                                 "line\nbreak", "separator \u2028", "lone \ud800 surrogate", "noncharacter \uffff"])
def test_non_printable_descriptions_are_refused_before_anything_is_written(studio, area_root, bad):
    before = config(area_root)
    body = json.dumps(tiny_area_body("ctrl_text", description=bad))     # a lone surrogate travels as a JSON escape
    r = studio.post(P, content=body.encode(), headers={**H, "Content-Type": "application/json"})
    assert r.status_code == 422, r.json()
    error = r.json()["error"]
    if error["code"] == "invalid_request":                  # a lone surrogate is not even a string to the contract
        assert error["details"]["errors"][0]["loc"] == ["body", "description"]
    else:
        assert [e["code"] for e in error["details"]["proposal"]["errors"]] == ["text_invalid"]
    assert svc.unprintable(bad) is not None and svc.unprintable("عربي – “quotes” é") is None
    assert config(area_root) == before
    assert not (svc.studio_dir(area_root) / "backups").exists()
    assert not [p.name for p in (area_root / "configs").iterdir() if p.name.startswith(".")]


def test_the_new_file_is_parsed_and_verified_in_memory_before_anything_is_written(studio, area_root, monkeypatch):
    order = []
    real_verify, real_write = svc.verify_text, svc.atomic_write
    monkeypatch.setattr(svc, "verify_text", lambda *a, **k: (order.append("verify"), real_verify(*a, **k))[1])
    monkeypatch.setattr(svc, "atomic_write", lambda *a, **k: (order.append("write"), real_write(*a, **k))[1])
    assert studio.post(P, json=tiny_area_body("ordered"), headers=H).status_code == 201
    assert order == ["verify", "write"]

    order.clear()
    before = config(area_root)

    def broken(*_a, **_k):
        order.append("verify")
        raise ValueError("simulated read-back difference")

    monkeypatch.setattr(svc, "verify_text", broken)
    r = studio.post(P, json=tiny_area_body("never_written_2"), headers=H)
    assert r.status_code == 500 and order == ["verify"] and config(area_root) == before


def test_a_file_changed_by_someone_else_meanwhile_is_not_replaced(studio, area_root, monkeypatch):
    assert studio.post(P, json={**tiny_area_body("earlier_area"), "shape": {**tiny_area_body("x")["shape"], "center": [
        TINY_CENTRE[0] + 0.03, TINY_CENTRE[1]]}}, headers=H).status_code == 201
    path = svc.config_path(area_root)
    real_verify = svc.verify_text

    def edit_meanwhile(*a, **k):
        out = real_verify(*a, **k)
        path.write_bytes(path.read_bytes() + b"# edited by hand meanwhile\n")
        return out

    monkeypatch.setattr(svc, "verify_text", edit_meanwhile)
    r = studio.post(P, json=tiny_area_body("raced"), headers=H)
    assert r.status_code == 409 and r.json()["error"]["code"] == "config_changed"
    assert path.read_bytes().endswith(b"# edited by hand meanwhile\n")
    assert "raced" not in yaml.safe_load(path.read_bytes())["areas"]


@pytest.mark.parametrize("name", ["nul", "con", "prn", "aux", "com0", "com9", "lpt1", "lpt9"])
def test_windows_device_names_are_reserved(studio, name):
    body = studio.post(f"{P}/proposal", json=tiny_area_body(name), headers=H).json()
    assert "name_reserved" in [e["code"] for e in body["errors"]]
    assert svc.windows_reserved(name.upper() + ".txt") and not svc.windows_reserved("console")


def test_another_process_holding_the_config_lock_makes_creation_wait_then_refuse(studio, area_root, monkeypatch):
    import subprocess
    import sys

    holder = subprocess.Popen(
        [sys.executable, "-c", "import sys\nfrom pathlib import Path\nfrom bns_studio.services import areas as a\n"
         "with a.config_lock(Path(sys.argv[1])):\n    print('held', flush=True)\n    sys.stdin.read()\n",
         str(area_root)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        assert svc.config_lock_file(area_root).parent == svc.studio_dir(area_root) / "locks"
        monkeypatch.setattr(svc, "CONFIG_LOCK_WAIT_S", 0.3)
        r = studio.post(P, json=tiny_area_body("locked_out"), headers=H)
        assert r.status_code == 409 and r.json()["error"]["code"] == "config_busy"
    finally:
        holder.stdin.close()
        holder.wait(timeout=30)
    assert studio.post(P, json=tiny_area_body("locked_out"), headers=H).status_code == 201


@pytest.mark.parametrize(("width", "height", "warning"),
                         [(50, 500, "too_small"), (3000, 3000, "too_large"), (5000, 5000, "too_large")])
def test_area_size_recommendations_do_not_block_creation_proposal(studio, width, height, warning):
    body = studio.post(f"{P}/proposal", json={**tiny_area_body("free_area"), "shape": {
        "kind": "rectangle", "center": list(TINY_CENTRE), "width_m": width, "height_m": height}}, headers=H).json()
    assert body["valid"], body["errors"]
    assert warning in [w["code"] for w in body["warnings"]]
