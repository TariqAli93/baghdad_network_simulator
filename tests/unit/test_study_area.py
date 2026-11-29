

def test_an_area_created_in_the_studio_is_recognised_by_its_marker_or_its_generated_description(tmp_path):
    """Studio-created areas are the user's data: they show their own name (an identifier, never translated), so
    the translation catalogue does not have to know them (tests/unit/test_i18n.py)."""
    from bns.geospatial.study_area import created_in_studio
    assert created_in_studio({"origin": "studio", "description": "anything"})
    generated = {"description": "Created in the studio on 2026-11-28 from a drawn circle; ..."}
    assert not created_in_studio(generated)                      # the description alone never counts
    assert not created_in_studio(generated, "older", tmp_path)   # ... nor without the studio's creation record
    (tmp_path / "outputs" / "studio" / "areas").mkdir(parents=True)
    (tmp_path / "outputs" / "studio" / "areas" / "older.json").write_text("{}", encoding="utf-8")
    assert created_in_studio(generated, "older", tmp_path)       # an entry from before origin: studio existed
    assert not created_in_studio({"role": "study district", "description": "The approved study district"})
    assert not created_in_studio({})
