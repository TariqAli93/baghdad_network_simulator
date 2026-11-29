

def test_an_area_created_in_the_studio_is_recognised_by_its_marker_or_its_generated_description():
    """Studio-created areas are the user's data: they show their own name (an identifier, never translated), so
    the translation catalogue does not have to know them (tests/unit/test_i18n.py)."""
    from bns.geospatial.study_area import created_in_studio
    assert created_in_studio({"origin": "studio", "description": "anything"})
    assert created_in_studio({"description": "Created in the studio on 2026-11-28 from a drawn circle; ..."})
    assert not created_in_studio({"role": "study district", "description": "The approved study district"})
    assert not created_in_studio({})
