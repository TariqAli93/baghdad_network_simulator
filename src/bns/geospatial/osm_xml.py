"""OpenStreetMap XML files (.osm) -> the Overpass JSON that osm_source.parse_buildings reads.

A local .osm file (saved by JOSM, downloaded from the editing API, or Overpass output in XML) holds nodes with
coordinates, ways that refer to nodes, and relations that refer to ways. The pipeline reads Overpass JSON in
"out geom" form (ways and relation members carry their coordinates), so the buildings of the file are
converted to that form: every way and relation with a `building` tag, its tags untouched, its geometry
resolved from the file's own nodes. Nothing is repaired or invented: a building way whose nodes are not all in
the file is kept without geometry (the parser counts it as skipped), a relation member way that is not in the
file is kept without geometry (counted as a missing member), objects an editor marked as deleted are left out.

The converted JSON is what is stored as the snapshot (with its own SHA-256); the original file is kept next to
it (scripts and the studio record both checksums).

Only plain OSM XML is read: a document type declaration or an entity declaration is refused (no entity
expansion, no external document). The check is made by the XML parser itself on the decoded document (expat
reads UTF-8, UTF-16 and byte-order marks), so no encoding hides a declaration from it.
"""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
from xml.parsers import expat


class _Declaration(ValueError):
    pass


def _refuse_declarations(raw: bytes) -> None:
    """Parse the document once with handlers that stop at a document type or entity declaration."""

    def refuse(*_args):
        raise _Declaration("The file declares a document type or entities; only plain OSM XML is read.")

    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.UnparsedEntityDeclHandler = refuse
    parser.NotationDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    try:
        parser.Parse(raw, True)
    except expat.ExpatError as exc:
        raise ValueError(f"Not readable as XML: {exc}") from None


def _deleted(elem) -> bool:
    return elem.get("action") == "delete" or elem.get("visible") == "false"


def _int(value, what: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{what} has no valid id: {value!r}") from None


def _coord(elem, what: str) -> tuple[float, float] | None:
    """(lat, lon) of an element with lat/lon attributes, None when it has neither."""
    lat, lon = elem.get("lat"), elem.get("lon")
    if lat is None and lon is None:
        return None
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        raise ValueError(f"{what} has no valid lat/lon: {lat!r}, {lon!r}") from None
    if not (-90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0):
        raise ValueError(f"{what} has a position outside WGS84: {lat}, {lon}")
    return la, lo


def _tags(elem) -> dict:
    return {t.get("k"): t.get("v", "") for t in elem.findall("tag") if t.get("k") is not None}


def overpass_from_osm_xml(raw: bytes) -> tuple[dict, dict]:
    """(Overpass JSON with the file's buildings, conversion report). ValueError for anything that is not OSM XML."""
    _refuse_declarations(raw)
    nodes: dict[int, tuple[float, float]] = {}
    ways: dict[int, dict] = {}
    relations: list[dict] = []
    report = {"nodes": 0, "ways": 0, "relations": 0, "building_ways": 0, "building_relations": 0,
              "ways_with_missing_nodes": 0, "missing_member_ways": 0, "deleted_skipped": 0}
    root = None
    depth = 0
    try:
        for event, elem in ET.iterparse(io.BytesIO(raw), events=("start", "end")):
            if event == "start":
                if root is None:
                    root = elem
                    if elem.tag != "osm":
                        raise ValueError(f"Not an OpenStreetMap file: the root element is <{elem.tag}>, not <osm>.")
                depth += 1
                continue
            depth -= 1
            if depth != 1:                         # only direct children of <osm> are objects
                continue
            if elem.tag == "node":
                report["nodes"] += 1
                nid = _int(elem.get("id"), "a node")
                position = _coord(elem, f"node {nid}")
                if _deleted(elem):
                    report["deleted_skipped"] += 1
                elif position is not None:
                    nodes[nid] = position
            elif elem.tag == "way":
                report["ways"] += 1
                wid = _int(elem.get("id"), "a way")
                if _deleted(elem):
                    report["deleted_skipped"] += 1
                else:
                    nds = elem.findall("nd")
                    ways[wid] = {"refs": [_int(n.get("ref"), f"a node of way {wid}") for n in nds],
                                 "coords": [_coord(n, f"a node of way {wid}") for n in nds], "tags": _tags(elem)}
            elif elem.tag == "relation":
                report["relations"] += 1
                rid = _int(elem.get("id"), "a relation")
                if _deleted(elem):
                    report["deleted_skipped"] += 1
                else:
                    members = []
                    for m in elem.findall("member"):
                        members.append({"type": m.get("type"), "ref": _int(m.get("ref"), f"a member of {rid}"),
                                        "role": m.get("role", ""),
                                        "coords": [_coord(n, f"a member of relation {rid}") for n in m.findall("nd")]})
                    relations.append({"id": rid, "members": members, "tags": _tags(elem)})
            elem.clear()
    except ET.ParseError as exc:
        raise ValueError(f"Not readable as XML: {exc}") from None
    if root is None:
        raise ValueError("The file is empty.")

    def way_geometry(wid: int, coords=None) -> list[dict] | None:
        if coords and all(c is not None for c in coords):
            return [{"lat": la, "lon": lo} for la, lo in coords]
        w = ways.get(wid)
        if w is None:
            return None
        if all(c is not None for c in w["coords"]) and w["coords"]:
            return [{"lat": la, "lon": lo} for la, lo in w["coords"]]
        if not all(r in nodes for r in w["refs"]):
            return None
        return [{"lat": nodes[r][0], "lon": nodes[r][1]} for r in w["refs"]]

    elements = []
    for wid, w in ways.items():
        if "building" not in w["tags"]:
            continue
        report["building_ways"] += 1
        element = {"type": "way", "id": wid, "nodes": w["refs"], "tags": w["tags"]}
        geometry = way_geometry(wid)
        if geometry is None:
            report["ways_with_missing_nodes"] += 1
        else:
            element["geometry"] = geometry
        elements.append(element)
    for r in relations:
        if "building" not in r["tags"]:
            continue
        report["building_relations"] += 1
        members = []
        for m in r["members"]:
            member = {"type": m["type"], "ref": m["ref"], "role": m["role"]}
            if m["type"] == "way":
                geometry = way_geometry(m["ref"], m["coords"])
                if geometry is None:
                    report["missing_member_ways"] += 1
                else:
                    member["geometry"] = geometry
            members.append(member)
        elements.append({"type": "relation", "id": r["id"], "members": members, "tags": r["tags"]})
    data = {"version": 0.6, "generator": f"bns.geospatial.osm_xml from {root.get('generator') or 'an OSM file'}",
            "elements": elements}
    return data, report
