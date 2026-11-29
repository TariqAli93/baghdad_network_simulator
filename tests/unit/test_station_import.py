"""Station import (CSV, GeoJSON, KML): files are read safely and every point is placed by the core's own placement
(bns.app.workspace.place), so roofs, monuments and the open-ground rule are the core's; refused rows carry a reason
code (the core's placement codes, or the reader's)."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from shapely.geometry import box

from bns.analysis import classification as cl
from bns.analysis.radio_system import RadioSystem
from bns.app import station_import as si
from bns.app import workspace as ws
from bns.geospatial.grid import outdoor_mask
from bns.geospatial.heights import Building, HeightRecord
from bns.geospatial.study_area import StudyArea
from bns.propagation import atmosphere as atm
from bns.simulation import experiment as ex
from bns.simulation.setup import SimulationConfig, sector_antennas

ROOT = Path(__file__).resolve().parents[2]
AREA = StudyArea("toy", "development fixture", False, 33.34, 44.42, (200.0, 200.0), 50.0)


def building(bid, polygon, height, tags=None):
    return Building(bid, polygon, dict(tags or {}), HeightRecord(height, "observed", "manual:test", "measured", bid))


TALL = building("way/1", box(-60, -60, -20, -20), 30.0)
MONUMENT = building("way/3", box(40, -60, 60, -40), 25.0, tags={"historic": "monument"})


@pytest.fixture
def ctx(tmp_path):
    scene = tmp_path / "scene"
    (scene / "meshes").mkdir(parents=True)
    (scene / "scene.xml").write_text("<scene version='2.1.0'/>", encoding="utf-8")
    system = RadioSystem.load(ROOT / "configs" / "radio_system.yaml")
    config = SimulationConfig.load(ROOT / "configs" / "simulation.yaml")
    profile = config.profile("standard")
    grid = AREA.receiver_grid(profile.cell_size_m, system.require("rx_height_m", mode="development"))
    buildings = [TALL, MONUMENT]
    site_rule = yaml.safe_load((ROOT / "configs" / "site_rule.yaml").read_text(encoding="utf-8"))
    baseline, _ = atm.load_conditions(ROOT / "configs" / "atmosphere.yaml")
    e = ex.Experiment(ROOT, AREA, "osm", "development", profile, system, config, ex.load_scenarios(ROOT), baseline,
                      "test", scene, {}, buildings, grid, outdoor_mask(grid, [b.polygon for b in buildings]),
                      sector_antennas(system, mode="development", polarization=config.polarization),
                      system.require("antenna_height_above_roof_m", mode="development"), site_rule=site_rule,
                      classification=cl.Classification(cl.BASELINE, cl.INCOMPLETE, cl.PENDING))
    return ws.Context.from_experiment(e)


def lonlat(x, y):
    lon, lat = AREA.transformer().transform(x, y, direction="INVERSE")
    return lon, lat


def to_local(lon, lat):
    return AREA.transformer().transform(lon, lat)


# ---------------------------------------------------------------- readers
def test_csv_with_lon_lat_or_x_y_columns_comments_bom_and_semicolons():
    lon, lat = lonlat(-40, -40)
    raw = f"﻿# stations of the field survey\nName;Lon;Lat;height_m\nA;{lon};{lat};\nB;{lon};{lat};12.5\n".encode()
    pts = si.read_points(raw, "csv")
    assert [(p.name, p.code) for p in pts] == [("A", None), ("B", None)]
    assert pts[0].lon == pytest.approx(lon) and pts[0].x is None and pts[1].height_m == 12.5
    xy = si.read_points(b"x,y\n-40,-40\n", "csv")
    assert (xy[0].x, xy[0].y, xy[0].lon, xy[0].name) == (-40.0, -40.0, None, "row 1")


@pytest.mark.parametrize(("raw", "code"), [(b"lon,lat\n44.4,abc\n", "not_a_number"),
                                           (b"lon,lat\n44.4,\n", "missing_coordinates"),
                                           (b"lon,lat\n200,33\n", "out_of_range"),
                                           (b"lon,lat\nnan,33\n", "out_of_range"),
                                           (b"lon,lat,height_m\n44.4,33.3,-3\n", "bad_height")])
def test_csv_rows_that_cannot_be_read_carry_a_reason(raw, code):
    assert si.read_points(raw, "csv")[0].code == code


@pytest.mark.parametrize(("raw", "code"), [(b"name,easting\nA,1\n", "columns"), (b"lon,lat,x,y\n1,2,3,4\n", "columns"),
                                           (b"", "empty"), (b"\xff\xfe\x00bad", "not_utf8")])
def test_csv_files_without_a_coordinate_pair_are_refused(raw, code):
    with pytest.raises(si.StationImportError) as e:
        si.read_points(raw, "csv")
    assert e.value.code == code


def test_geojson_points_and_non_points():
    lon, lat = lonlat(-40, -40)
    doc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": {"name": "R"}},
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[lon, lat], [lon, lat]]},
         "properties": {}},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat, 30.0]},
         "properties": {"height_m": 9}}]}
    pts = si.read_points(json.dumps(doc).encode(), "geojson")
    assert [(p.name, p.code) for p in pts] == [("R", None), ("feature 2", "not_a_point"), ("feature 3", None)]
    assert pts[2].height_m == 9.0                                         # a z coordinate is never a height
    with pytest.raises(si.StationImportError):
        si.read_points(b'{"type": "Topology"}', "geojson")


@pytest.mark.parametrize("props", [[1], "a string", 7, True])
def test_geojson_properties_that_are_not_an_object_refuse_that_row(props):
    """properties: [1] (and any other non-object) is a reason on its row, never an exception (Phase 5 review)."""
    lon, lat = lonlat(-40, -40)
    doc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": props},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": None},
        "not a feature"]}
    pts = si.read_points(json.dumps(doc).encode(), "geojson")
    assert [(p.name, p.code) for p in pts] == [("feature 1", "bad_properties"), ("feature 2", None),
                                               ("feature 3", "not_a_point")]


def test_kml_placemarks_with_namespaces_and_no_entities():
    lon, lat = lonlat(-40, -40)
    kml = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
 <Placemark><name>Roof</name><Point><coordinates>{lon},{lat},0</coordinates></Point></Placemark>
 <Placemark><name>Road</name><LineString><coordinates>{lon},{lat} {lon},{lat}</coordinates></LineString></Placemark>
 <Folder><Placemark><name>Mast</name><ExtendedData><Data name="height_m"><value>15</value></Data></ExtendedData>
   <Point><coordinates> {lon} , {lat} </coordinates></Point></Placemark></Folder>
</Document></kml>""".encode()
    pts = si.read_points(kml, "kml")
    assert [(p.name, p.code) for p in pts] == [("Roof", None), ("Road", "not_a_point"), ("Mast", None)]
    assert pts[2].height_m == 15.0
    bomb = b'<?xml version="1.0"?><!DOCTYPE kml [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><kml>&b;</kml>'
    with pytest.raises(si.StationImportError) as e:
        si.read_points(bomb, "kml")
    assert e.value.code == "declaration"
    external = b'<?xml version="1.0"?><!DOCTYPE kml SYSTEM "file:///etc/passwd"><kml/>'
    with pytest.raises(si.StationImportError):
        si.read_points(external, "kml")


def test_size_and_row_limits():
    with pytest.raises(si.StationImportError) as e:
        si.read_points(b"lon,lat\n" + b"44.4,33.3\n" * (si.MAX_ROWS + 1), "csv")
    assert e.value.code == "too_many_rows"
    with pytest.raises(si.StationImportError) as e:
        si.read_points(b"x" * (si.MAX_BYTES + 1), "csv")
    assert e.value.code == "too_large"
    with pytest.raises(si.StationImportError) as e:
        si.read_points(b"lon,lat\n1,2\n", "shp")
    assert e.value.code == "format"


# ---------------------------------------------------------------- placement through the core
def test_points_are_placed_by_the_core_with_its_reason_codes(ctx):
    template = replace(ws.StationTemplate.baseline(ctx), hypothetical_height_m=None)
    existing = [ws.place(ctx, -40, -40, template, [])]                      # S1 already on way/1
    raw = "\n".join(["name,x,y,height_m", "roof again,-30,-30,", "monument,50,-50,", "open,0,80,",
                     "open with height,0,80,12", "far,900,0,", "bad,abc,0,"]).encode()
    rows = si.place_points(ctx, si.read_points(raw, "csv"), template, existing, to_local)
    assert [(r.name, r.code) for r in rows] == [("roof again", "duplicate"), ("monument", "monument"),
                                                 ("open", "height_needed"), ("open with height", None),
                                                 ("far", "outside"), ("bad", "not_a_number")]
    ok = rows[3].station
    assert ok.mount == ws.HYPOTHETICAL and ok.antenna_height_m == 12.0 and ok.station_id == "S2"
    assert rows[1].message and rows[4].values["hx"] > 0


def test_lon_lat_points_land_on_the_roof_through_the_area_projection(ctx):
    template = ws.StationTemplate.baseline(ctx)
    lon, lat = lonlat(-40, -40)
    rows = si.place_points(ctx, si.read_points(f"name,lon,lat\nA,{lon},{lat}\nB,{lon},{lat}\n".encode(), "csv"),
                           template, [], to_local)
    a, b = rows
    assert a.code is None and a.station.mount == ws.ROOFTOP and a.station.building_id == "way/1"
    assert a.station == ws.place(ctx, -40, -40, template, [])              # exactly the core's station
    assert b.code == "duplicate"                                            # the same roof twice in one file
