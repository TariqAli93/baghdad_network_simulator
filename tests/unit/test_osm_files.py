"""Local OpenStreetMap files: .osm XML -> the Overpass JSON the pipeline reads, and storing a snapshot that did
not come from a download (bns.geospatial.osm_xml, osm_source.store_snapshot / building_extent).

No network: every input is a small synthetic file.
"""

import hashlib
import json

import pytest

from bns.geospatial import osm_source, osm_xml
from bns.geospatial.study_area import StudyArea

AREA = StudyArea(name="test_area", role="provisional study area", approved=False,
                 center_lat=33.328, center_lon=44.4085, receiver_size_m=(400.0, 200.0), margin_m=100.0)


def lonlat(points):
    t = AREA.transformer()
    return [t.transform(x, y, direction="INVERSE") for x, y in points]


SQUARE = [(0, 0), (20, 0), (20, 20), (0, 20), (0, 0)]
OUTER = [(40, 0), (80, 0), (80, 40), (40, 40), (40, 0)]
INNER = [(50, 10), (70, 10), (70, 30), (50, 30), (50, 10)]


def xml_file(points_by_way: dict[int, list], tags_by_way: dict[int, dict], relation: str = "",
             header: str = "") -> bytes:
    nodes, ways, nid = [], [], 1000
    for wid, pts in points_by_way.items():
        refs = []
        for lon, lat in lonlat(pts[:-1]):
            nodes.append(f'<node id="{nid}" lat="{lat!r}" lon="{lon!r}" version="1"/>')
            refs.append(nid)
            nid += 1
        refs.append(refs[0])
        tags = "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags_by_way.get(wid, {}).items())
        ways.append(f'<way id="{wid}" version="1">' + "".join(f'<nd ref="{r}"/>' for r in refs) + tags + "</way>")
    body = "\n".join(nodes + ways) + relation
    return (f'<?xml version="1.0" encoding="UTF-8"?>{header}\n<osm version="0.6" generator="JOSM">\n'
            f"{body}\n</osm>\n").encode()


def overpass_way(wid, pts, tags):
    return {"type": "way", "id": wid, "tags": tags,
            "geometry": [{"lat": lat, "lon": lon} for lon, lat in lonlat(pts)]}


def test_building_ways_of_an_osm_file_parse_like_the_overpass_snapshot():
    raw = xml_file({7: SQUARE, 8: SQUARE}, {7: {"building": "yes", "height": "12"}, 8: {"highway": "service"}})
    data, report = osm_xml.overpass_from_osm_xml(raw)
    expected = {"elements": [overpass_way(7, SQUARE, {"building": "yes", "height": "12"})]}
    got, got_report = osm_source.parse_buildings(data, AREA.transformer())
    want, want_report = osm_source.parse_buildings(expected, AREA.transformer())
    assert [b.building_id for b in got] == ["way/7"] == [b.building_id for b in want]
    assert got[0].tags == want[0].tags == {"building": "yes", "height": "12"}
    assert got[0].polygon.area == pytest.approx(400.0, rel=1e-6)
    assert got[0].polygon.symmetric_difference(want[0].polygon).area < 1e-6
    assert got_report == want_report
    assert report["building_ways"] == 1 and report["building_relations"] == 0


def test_a_multipolygon_relation_keeps_its_courtyard():
    relation = ('<relation id="5" version="1"><member type="way" ref="21" role="outer"/>'
                '<member type="way" ref="22" role="inner"/><tag k="type" v="multipolygon"/>'
                '<tag k="building" v="yes"/></relation>')
    raw = xml_file({21: OUTER, 22: INNER}, {}, relation)
    data, report = osm_xml.overpass_from_osm_xml(raw)
    buildings, parse_report = osm_source.parse_buildings(data, AREA.transformer())
    assert [b.building_id for b in buildings] == ["relation/5"]
    assert buildings[0].polygon.area == pytest.approx(40 * 40 - 20 * 20, rel=1e-6)
    assert parse_report["relations_with_missing_members"] == 0
    assert report["building_relations"] == 1


def test_members_missing_from_the_file_are_kept_without_geometry_and_counted():
    relation = ('<relation id="6" version="1"><member type="way" ref="21" role="outer"/>'
                '<member type="way" ref="99" role="inner"/><tag k="building" v="yes"/></relation>')
    data, report = osm_xml.overpass_from_osm_xml(xml_file({21: OUTER}, {}, relation))
    _, parse_report = osm_source.parse_buildings(data, AREA.transformer())
    assert report["missing_member_ways"] == 1
    assert parse_report["relations_with_missing_members"] == 1


def test_a_building_way_with_missing_nodes_is_reported_and_skipped_by_the_parser():
    raw = xml_file({7: SQUARE}, {7: {"building": "yes"}})
    first = raw.index(b'<node id="1000"')                 # drop the way's first node from the file
    raw = raw[:first] + raw[raw.index(b"/>", first) + 2:]
    data, report = osm_xml.overpass_from_osm_xml(raw)
    assert report["ways_with_missing_nodes"] == 1
    buildings, parse_report = osm_source.parse_buildings(data, AREA.transformer())
    assert buildings == [] and parse_report["skipped"] == {"way is not a closed ring": 1}


def test_deleted_objects_of_an_editor_file_are_left_out():
    raw = xml_file({7: SQUARE, 9: OUTER}, {7: {"building": "yes"}, 9: {"building": "yes"}})
    raw = raw.replace(b'<way id="9" version="1">', b'<way id="9" version="1" action="delete">')
    data, report = osm_xml.overpass_from_osm_xml(raw)
    assert [e["id"] for e in data["elements"]] == [7] and report["deleted_skipped"] == 1


def test_overpass_out_geom_xml_with_coordinates_on_the_nodes_is_read():
    pts = lonlat(SQUARE)
    nds = "".join(f'<nd ref="{i}" lat="{lat!r}" lon="{lon!r}"/>' for i, (lon, lat) in enumerate(pts))
    raw = (f'<?xml version="1.0"?><osm version="0.6" generator="Overpass API"><way id="3">{nds}'
           '<tag k="building" v="yes"/></way></osm>').encode()
    data, _ = osm_xml.overpass_from_osm_xml(raw)
    buildings, _ = osm_source.parse_buildings(data, AREA.transformer())
    assert buildings[0].polygon.area == pytest.approx(400.0, rel=1e-6)


@pytest.mark.parametrize("raw", [
    b"not xml at all",
    b'<?xml version="1.0"?><gpx version="1.1"></gpx>',
    b'<?xml version="1.0"?><!DOCTYPE osm [<!ENTITY a "aaaa">]><osm version="0.6">&a;</osm>',
    b'<?xml version="1.0"?><osm version="0.6"><node id="1" lat="x" lon="44"/></osm>',
])
def test_files_that_are_not_plain_osm_xml_are_refused(raw):
    with pytest.raises(ValueError):
        osm_xml.overpass_from_osm_xml(raw)


# --- storing a snapshot ---------------------------------------------------------------------


def test_a_stored_snapshot_loads_with_its_hash_and_records_where_it_came_from(tmp_path):
    raw = json.dumps({"elements": [overpass_way(7, SQUARE, {"building": "yes"})]}).encode()
    meta = osm_source.store_snapshot(tmp_path, "new_area", raw, source={"kind": "file", "format": "overpass_json"},
                                     area_info={"name": "new_area"}, bbox=AREA.bbox_degrees())
    assert meta["sha256"] == hashlib.sha256(raw).hexdigest()
    assert meta["source"]["kind"] == "file" and meta["licence"] == osm_source.LICENCE
    assert "endpoint" not in meta and meta["imported_utc"]
    data, loaded = osm_source.load_snapshot(tmp_path, "new_area")
    assert loaded == meta and data["elements"][0]["id"] == 7
    assert (tmp_path / "new_area.json").read_bytes() == raw


def test_a_snapshot_is_never_overwritten(tmp_path):
    raw = json.dumps({"elements": []}).encode()
    osm_source.store_snapshot(tmp_path, "kept", raw, source={"kind": "file"})
    before = (tmp_path / "kept.meta.json").read_bytes()
    with pytest.raises(FileExistsError, match="kept"):
        osm_source.store_snapshot(tmp_path, "kept", b'{"elements": [1]}', source={"kind": "file"})
    assert (tmp_path / "kept.json").read_bytes() == raw and (tmp_path / "kept.meta.json").read_bytes() == before


@pytest.mark.parametrize("raw", [b"[]", b'{"elements": {}}', b"{not json", b'{"other": []}'])
def test_only_overpass_json_is_stored(tmp_path, raw):
    with pytest.raises(ValueError):
        osm_source.store_snapshot(tmp_path, "bad", raw, source={"kind": "file"})
    assert not list(tmp_path.iterdir())


def test_the_building_extent_of_a_snapshot():
    data = {"elements": [overpass_way(7, SQUARE, {"building": "yes"}), overpass_way(8, OUTER, {"highway": "x"}),
                         {"type": "node", "id": 1, "lat": 10.0, "lon": 10.0}]}
    extent = osm_source.building_extent(data)
    lons = [p[0] for p in lonlat(SQUARE)]
    lats = [p[1] for p in lonlat(SQUARE)]
    assert extent["buildings"] == 1 and extent["elements"] == 3
    assert extent["bounds_west_south_east_north"] == pytest.approx([min(lons), min(lats), max(lons), max(lats)])
    assert osm_source.building_extent({"elements": []})["bounds_west_south_east_north"] is None


# --- encodings: the declaration check reads the document, not its bytes ----------------------------


def test_utf16_and_bom_files_are_read():
    text = xml_file({7: SQUARE}, {7: {"building": "yes"}}).decode()
    for raw in (text.replace('encoding="UTF-8"', 'encoding="UTF-16"').encode("utf-16"),
                b"\xef\xbb\xbf" + text.encode("utf-8")):
        data, report = osm_xml.overpass_from_osm_xml(raw)
        assert report["building_ways"] == 1 and data["elements"][0]["id"] == 7


@pytest.mark.parametrize("declaration", ['<!DOCTYPE osm [<!ENTITY a "aaaa">]>', "<!DOCTYPE osm>",
                                         '<!DOCTYPE osm SYSTEM "http://example.invalid/osm.dtd">'])
@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-be", "utf-8-sig"])
def test_declarations_are_refused_in_any_encoding(declaration, encoding):
    xml_encoding = {"utf-16": "UTF-16", "utf-16-be": "UTF-16BE", "utf-8-sig": "UTF-8"}[encoding]
    text = (f'<?xml version="1.0" encoding="{xml_encoding}"?>{declaration}<osm version="0.6">'
            '<node id="1" lat="33.3" lon="44.4"/></osm>')
    raw = text.encode(encoding)
    if encoding == "utf-16-be":
        raw = b"\xfe\xff" + raw
    with pytest.raises(ValueError, match="declar"):
        osm_xml.overpass_from_osm_xml(raw)
