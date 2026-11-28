"""The student's per-stage roadmap recommendations (outputs/roadmap/student_recommendations.json), written as the
legacy Roadmap page writes them; always against a temporary root here."""

import json

import pytest

from bns.app import roadmap_notes as rn


def test_reading_a_missing_or_unreadable_file(tmp_path):
    assert rn.read(tmp_path) == ({}, None)
    rn.path(tmp_path).parent.mkdir(parents=True)
    rn.path(tmp_path).write_text("{not json", encoding="utf-8")
    notes, problem = rn.read(tmp_path)
    assert notes == {} and "student_recommendations.json" in problem


def test_saving_keeps_the_legacy_format_and_the_other_stages(tmp_path):
    rn.path(tmp_path).parent.mkdir(parents=True)
    rn.path(tmp_path).write_text(json.dumps({"spectrum": {"text": "old", "saved_utc": "2026-11-27T10:00:00+00:00"}}),
                                 encoding="utf-8")
    note = rn.save(tmp_path, "preparation", "توصية: إعادة استخدام مواقع 5G", stages=("preparation", "spectrum"),
                   now="2026-11-28T09:30:00+00:00")
    assert note == {"text": "توصية: إعادة استخدام مواقع 5G", "saved_utc": "2026-11-28T09:30:00+00:00"}
    raw = rn.path(tmp_path).read_text(encoding="utf-8")
    assert "توصية" in raw                                      # ensure_ascii=False, as the legacy page writes it
    assert json.loads(raw) == {"spectrum": {"text": "old", "saved_utc": "2026-11-27T10:00:00+00:00"},
                               "preparation": note}
    assert raw == json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
    assert not list(rn.path(tmp_path).parent.glob("*.tmp"))


def test_unknown_stages_long_texts_and_stale_edits_are_refused(tmp_path):
    with pytest.raises(rn.NoteError, match="stage"):
        rn.save(tmp_path, "launch", "x", stages=("preparation",))
    with pytest.raises(rn.NoteError, match="characters"):
        rn.save(tmp_path, "preparation", "x" * (rn.MAX_CHARS + 1), stages=("preparation",))
    rn.save(tmp_path, "preparation", "first", stages=("preparation",), now="2026-11-28T09:00:00+00:00")
    with pytest.raises(rn.NoteConflict) as e:
        rn.save(tmp_path, "preparation", "second", stages=("preparation",), base_saved_utc=None)
    assert e.value.current == {"text": "first", "saved_utc": "2026-11-28T09:00:00+00:00"}
    rn.save(tmp_path, "preparation", "second", stages=("preparation",), base_saved_utc="2026-11-28T09:00:00+00:00")
    assert rn.read(tmp_path)[0]["preparation"]["text"] == "second"
