"""Phase 7 functional completion audit (docs/web-studio/phase7-functional-completion-audit.md), review follow-ups:

- every refusal code of a project-archive import or export, and every conflict of an import plan, has a text in both
  interface languages (the interface translates by code; the server's English message is a detail only);
- a study area created in the studio records how its boundary was made: a centre and size typed in, an outline drawn
  on the map, or the boundary of another study area copied exactly (checked, never trusted), in the configuration's
  comment, the description, the creation record and the API, so no area claims to be "drawn" when it was typed in.
Written against a TEMPORARY repository root (area_tree); the repository's configs are never touched.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml
from area_tree import TINY_CENTRE, H, tiny_area_body

from bns.runtime import PROJECT_ROOT
from bns_studio.services import archive as ar
from bns_studio.services import areas as svc

P = "/api/v1/study-areas"
LOCALES = PROJECT_ROOT / "frontend" / "src" / "features" / "data" / "locales"


def _catalogue(lang: str) -> dict:
    return json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ archive refusals and conflicts have texts
def test_every_archive_refusal_code_raised_is_registered():
    source = Path(ar.__file__).read_text(encoding="utf-8")
    raised = set(re.findall(r'ArchiveError\(\s*"([a-z_]+)"', source))
    assert raised, "no refusal found: the pattern no longer matches the service"
    assert raised <= set(ar.ARCHIVE_CODES), sorted(raised - set(ar.ARCHIVE_CODES))
    # the API adds none of its own beyond the service's (api/data.py raises archive_too_large and archive_busy)
    api = (Path(ar.__file__).parents[1] / "api" / "data.py").read_text(encoding="utf-8")
    assert {c for c in re.findall(r'"archive_([a-z_]+)"', api)} <= set(ar.ARCHIVE_CODES)


def test_every_conflict_of_an_import_plan_carries_a_registered_code():
    source = Path(ar.__file__).read_text(encoding="utf-8")
    appended = re.findall(r"plan\.conflicts\.append\(\{(.*?)\}\)", source, re.S)
    assert appended
    for body in appended:
        code = re.search(r'"code":\s*"([a-z_]+)"', body)
        assert code and code.group(1) in ar.CONFLICT_CODES, body[:120]


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_every_archive_code_has_a_text_in_the_interface(lang):
    archives = _catalogue(lang)["archives"]
    missing = [c for c in ar.ARCHIVE_CODES if not str(archives.get("codes", {}).get(c, "")).strip()]
    conflicts = archives.get("conflictCodes", {})
    missing += [f"conflict:{c}" for c in ar.CONFLICT_CODES if not str(conflicts.get(c, "")).strip()]
    assert missing == []


# ------------------------------------------------------------------ how an area's boundary was made
def _entry(root: Path, name: str) -> dict:
    return yaml.safe_load((root / "configs" / "study_area.yaml").read_text(encoding="utf-8"))["areas"][name]


def _comment(root: Path, name: str) -> str:
    lines = (root / "configs" / "study_area.yaml").read_text(encoding="utf-8").splitlines()
    i = lines.index(f"  {name}:")
    return lines[i - 1]


def _record(root: Path, name: str) -> dict:
    return json.loads((svc.studio_dir(root) / "areas" / f"{name}.json").read_text(encoding="utf-8"))


def _listed(studio, name: str) -> dict:
    return next(a for a in studio.get(P).json() if a["name"] == name)


def test_a_centre_and_size_typed_in_is_recorded_as_entered_never_as_drawn(studio, area_root):
    r = studio.post(P, json=tiny_area_body("typed_area"), headers=H)
    assert r.status_code == 201, r.json()
    description = _entry(area_root, "typed_area")["description"]
    assert description.startswith("Created in the studio on ")           # the core's marker of a studio area
    assert "entered centre and size" in description and "drawn" not in description
    assert description.endswith("test area")
    assert "entered centre and size" in _comment(area_root, "typed_area")
    assert "drawn" not in _comment(area_root, "typed_area")
    record = _record(area_root, "typed_area")
    assert (record["method"], record["copied_from"], record["user_description"]) == ("entered", None, "test area")
    creation = _listed(studio, "typed_area")["creation"]
    assert (creation["method"], creation["kind"], creation["copied_from"]) == ("entered", "rectangle", None)
    assert creation["user_description"] == "test area"


def test_a_drawn_rectangle_stays_drawn(studio, area_root):
    lon, lat = TINY_CENTRE
    body = {"name": "drawn_box", "margin_m": 150, "description": "",
            "shape": {"kind": "rectangle", "bounds": [lon - 0.003, lat - 0.002, lon + 0.003, lat + 0.002]}}
    assert studio.post(P, json=body, headers=H).status_code == 201
    assert "from a drawn rectangle" in _entry(area_root, "drawn_box")["description"]
    assert "from a drawn rectangle" in _comment(area_root, "drawn_box")
    creation = _listed(studio, "drawn_box")["creation"]
    assert (creation["method"], creation["kind"], creation["user_description"]) == ("drawn", "rectangle", None)


def test_a_copied_boundary_names_its_source_and_must_equal_it(studio, area_root):
    assert studio.post(P, json=tiny_area_body("source_area", margin_m=120.0), headers=H).status_code == 201
    copy = tiny_area_body("copy_area", margin_m=120.0, description="", copied_from="source_area")
    r = studio.post(P, json=copy, headers=H)
    assert r.status_code == 201, r.json()
    description = _entry(area_root, "copy_area")["description"]
    assert description.startswith("Created in the studio on ")
    assert "boundary of the study area source_area" in description
    assert "source_area" in _comment(area_root, "copy_area")
    assert _record(area_root, "copy_area")["copied_from"] == "source_area"
    creation = _listed(studio, "copy_area")["creation"]
    assert (creation["method"], creation["copied_from"]) == ("copied", "source_area")
    # the same rectangle and margin as the source, as the core loads them
    src, dst = _entry(area_root, "source_area"), _entry(area_root, "copy_area")
    keys = ("center", "receiver_area_m", "margin_m")
    assert [src[k] for k in keys] == [dst[k] for k in keys]


@pytest.mark.parametrize(("change", "code"), [
    ({"margin_m": 150.0}, "copy_mismatch"),                                          # another margin
    ({"shape": {"kind": "rectangle", "center": list(TINY_CENTRE), "width_m": 610.0, "height_m": 500.0}},
     "copy_mismatch"),                                                               # another size
    ({"copied_from": "no_such_area"}, "copy_unknown_area"),
])
def test_a_copy_that_is_not_the_source_boundary_is_refused_and_nothing_written(studio, area_root, change, code):
    assert studio.post(P, json=tiny_area_body("origin_area", margin_m=120.0), headers=H).status_code == 201
    before = (area_root / "configs" / "study_area.yaml").read_bytes()
    body = {**tiny_area_body("bad_copy", margin_m=120.0, copied_from="origin_area"), **change}
    r = studio.post(P, json=body, headers=H)
    assert r.status_code == 422 and r.json()["error"]["code"] == code, r.json()
    assert (area_root / "configs" / "study_area.yaml").read_bytes() == before


def test_an_earlier_record_reports_its_real_method_from_the_recorded_shape(studio, area_root):
    """Areas created before this fix were described as "drawn" whatever the input; the API reads the method from the
    recorded shape (a centre with a size is a typed-in rectangle) and never rewrites the stored description."""
    assert studio.post(P, json=tiny_area_body("older_area"), headers=H).status_code == 201
    path = svc.studio_dir(area_root) / "areas" / "older_area.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    for key in ("method", "copied_from", "user_description"):
        record.pop(key)
    record["description"] = ("Created in the studio on 2026-11-28 from a drawn rectangle; the simulated area is its "
                             "enclosing rectangle 600 m x 500 m (the outline is shown only). my note")
    path.write_text(json.dumps(record), encoding="utf-8")
    creation = _listed(studio, "older_area")["creation"]
    assert (creation["method"], creation["copied_from"]) == ("entered", None)
    assert creation["user_description"] == "my note"
