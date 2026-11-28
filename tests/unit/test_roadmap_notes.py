"""The student's per-stage roadmap recommendations (outputs/roadmap/student_recommendations.json), written as the
legacy Roadmap page writes them; always against a temporary root here."""

import json

import pytest

from bns.app import roadmap_notes as rn

STAGES = ("preparation", "spectrum")


def test_reading_a_missing_or_unreadable_file_names_no_absolute_path(tmp_path):
    assert rn.read(tmp_path) == ({}, None)
    rn.path(tmp_path).parent.mkdir(parents=True)
    rn.path(tmp_path).write_text("{not json", encoding="utf-8")
    notes, problem = rn.read(tmp_path)
    assert notes == {} and problem.startswith("outputs/roadmap/student_recommendations.json could not be read")
    assert str(tmp_path) not in problem and "\\" not in problem
    rn.path(tmp_path).unlink()
    rn.path(tmp_path).mkdir()                                      # a folder where the file belongs: an OSError
    notes, problem = rn.read(tmp_path)
    assert notes == {} and str(tmp_path) not in problem and problem.startswith("outputs/roadmap/")


def test_saving_keeps_the_legacy_format_and_the_other_stages(tmp_path):
    rn.path(tmp_path).parent.mkdir(parents=True)
    rn.path(tmp_path).write_text(json.dumps({"spectrum": {"text": "old", "saved_utc": "2026-11-27T10:00:00+00:00"}}),
                                 encoding="utf-8")
    note = rn.save(tmp_path, "preparation", "توصية: إعادة استخدام مواقع 5G", stages=STAGES,
                   now="2026-11-28T09:30:00+00:00")
    assert note == {"text": "توصية: إعادة استخدام مواقع 5G", "saved_utc": "2026-11-28T09:30:00+00:00"}
    raw = rn.path(tmp_path).read_text(encoding="utf-8")
    assert "توصية" in raw                                      # ensure_ascii=False, as the legacy page writes it
    assert json.loads(raw) == {"spectrum": {"text": "old", "saved_utc": "2026-11-27T10:00:00+00:00"},
                               "preparation": note}
    assert raw == json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
    assert not list(rn.path(tmp_path).parent.glob("*.tmp"))


def test_unknown_stages_and_long_texts_are_refused(tmp_path):
    with pytest.raises(rn.NoteError, match="stage"):
        rn.save(tmp_path, "launch", "x", stages=STAGES)
    with pytest.raises(rn.NoteError, match="characters"):
        rn.save(tmp_path, "preparation", "x" * (rn.MAX_CHARS + 1), stages=STAGES)


def test_the_token_follows_the_content_so_two_saves_in_one_second_never_overwrite_silently(tmp_path):
    same_second = "2026-11-28T09:00:00+00:00"
    assert rn.token(None) is None
    first = rn.save(tmp_path, "preparation", "first", stages=STAGES, now=same_second, base_token=None)
    seen = rn.token(first)                                        # an editor opens the first note
    second = rn.save(tmp_path, "preparation", "second", stages=STAGES, now=same_second, base_token=seen)
    assert second["saved_utc"] == first["saved_utc"] and rn.token(second) != seen
    with pytest.raises(rn.NoteConflict) as e:                     # another editor still holds the first note
        rn.save(tmp_path, "preparation", "third", stages=STAGES, now=same_second, base_token=seen)
    assert e.value.current == second
    with pytest.raises(rn.NoteConflict):                          # "no note yet" while one exists
        rn.save(tmp_path, "preparation", "fourth", stages=STAGES, base_token=None)
    rn.save(tmp_path, "preparation", "fifth", stages=STAGES, base_token=rn.token(second))
    assert rn.read(tmp_path)[0]["preparation"]["text"] == "fifth"
