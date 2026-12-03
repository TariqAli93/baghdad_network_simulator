"""Observations recorded in the studio -> the fieldwork CSV that scripts/build_dataset.py --observations reads
(bns.geospatial.heights.write_observations_csv).

The file must read back, with the script's own reader, into exactly the rows given, and the core's observation
rules must then classify them as the fieldwork template's rows would be (measured/documented = observed, storey
count/visual estimate = estimated).
"""

import csv
import hashlib
import importlib.util

import pytest
from shapely.geometry import box

from bns.geospatial import heights as ht

POLICY = ht.HeightPolicy(storey_height_m=3.0, placeholder_height_m=9.0, max_plausible_height_m=250.0)


def read_like_build_dataset(path):
    """scripts/build_dataset.py: csv.DictReader over the lines that do not start with '#'."""
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(line for line in handle if not line.startswith("#")))


def template_fields(repo_root):
    spec = importlib.util.spec_from_file_location("fieldwork_package", repo_root / "scripts" / "fieldwork_package.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)                  # top level only: main() is guarded
    return module.TEMPLATE_FIELDS


def test_the_columns_are_those_of_the_fieldwork_template(repo_root):
    assert list(ht.OBSERVATION_FIELDS) == template_fields(repo_root)


ROWS = [
    {"building_id": "way/1", "priority": "P0", "method_class": "measured", "height_m": 31.5, "storeys": None,
     "method": "", "source": "laser rangefinder, photo 12", "date": "2026-11-28", "uncertainty_m": 0.5,
     "observer": "T. Ali", "notes": "roof parapet included"},
    {"building_id": "relation/9#p2", "priority": "S", "method_class": "storey_count", "height_m": None,
     "storeys": 7, "method": "", "source": "", "date": "2026-11-28", "uncertainty_m": None,
     "observer": "T. Ali", "notes": 'counted "from the street", twice'},
]


def test_written_rows_read_back_unchanged_with_the_scripts_reader(tmp_path):
    path = tmp_path / "studio-20261128T120000Z.csv"
    sha = ht.write_observations_csv(path, ROWS, comment="exported from the studio")
    assert sha == hashlib.sha256(path.read_bytes()).hexdigest()
    assert path.read_text(encoding="utf-8").startswith("# exported from the studio\n")
    back = read_like_build_dataset(path)
    assert [r["building_id"] for r in back] == ["way/1", "relation/9#p2"]
    assert back[0]["height_m"] == "31.5" and back[0]["storeys"] == "" and back[0]["uncertainty_m"] == "0.5"
    assert back[1]["storeys"] == "7" and back[1]["height_m"] == "" and \
        back[1]["notes"] == 'counted "from the street", twice'
    assert back[0]["map_no"] == "" and set(back[0]) == set(ht.OBSERVATION_FIELDS)


def test_the_core_classifies_the_exported_rows_as_the_fieldwork_rules_say(tmp_path):
    path = tmp_path / "obs.csv"
    ht.write_observations_csv(path, ROWS, comment="test")
    rows = read_like_build_dataset(path)
    placeholder = ht.HeightRecord(9.0, ht.PLACEHOLDER, "placeholder", "default", "OpenStreetMap way/1")
    buildings = [ht.Building("way/1", box(0, 0, 10, 10), {}, placeholder),
                 ht.Building("relation/9#p2", box(20, 0, 30, 10), {}, placeholder)]
    out, unmatched = ht.apply_manual_observations(buildings, rows, path.name, storey_height_m=3.0, max_height_m=250.0)
    assert unmatched == []
    measured, counted = out[0].height, out[1].height
    assert (measured.height_m, measured.category, measured.source) == (31.5, ht.OBSERVED, "manual:obs.csv")
    assert measured.uncertainty_m == 0.5 and "laser rangefinder" in measured.reference
    assert (counted.height_m, counted.category) == (21.0, ht.ESTIMATED)
    assert "7 storeys x 3 m" in counted.method and counted.original["observed_storeys"] == 7
    assert measured.superseded == placeholder


def test_an_existing_file_is_never_overwritten(tmp_path):
    path = tmp_path / "obs.csv"
    ht.write_observations_csv(path, ROWS[:1], comment="first")
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        ht.write_observations_csv(path, ROWS, comment="second")
    assert path.read_bytes() == before


@pytest.mark.parametrize("bad", [{"building_id": ""}, {"method_class": "guess"}, {"other_column": 1},
                                 {"notes": "line\nbreak"}, {"building_id": "#way/1"}])
def test_rows_the_reader_would_misread_are_refused(tmp_path, bad):
    row = dict(ROWS[0], **bad)
    with pytest.raises(ValueError):
        ht.write_observations_csv(tmp_path / "obs.csv", [row], comment="x")
    assert not (tmp_path / "obs.csv").exists()


def test_the_comment_is_one_line(tmp_path):
    with pytest.raises(ValueError):
        ht.write_observations_csv(tmp_path / "obs.csv", ROWS, comment="two\nlines")


def test_the_same_rows_render_to_the_same_bytes_the_writer_stores(tmp_path):
    raw = ht.render_observations_csv(ROWS, comment="same")
    assert raw == ht.render_observations_csv([dict(r) for r in ROWS], comment="same")
    sha = ht.write_observations_csv(tmp_path / "obs.csv", ROWS, comment="same")
    assert (tmp_path / "obs.csv").read_bytes() == raw and sha == hashlib.sha256(raw).hexdigest()
