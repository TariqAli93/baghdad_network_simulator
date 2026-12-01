from bns.app.plan_comparison import differences


def test_comparison_requires_equal_scientific_scope():
    a = {"area_revision": ["area", "v1", "hash"], "grid": {"height_m": 1.5},
         "outdoor_mask": [[4, 4], "mask"], "radio": {"load": 1.0}, "metric": "p5"}
    assert differences(a, dict(a)) == []
    for key in a:
        changed = {**a, key: "different"}
        assert differences(a, changed) == [key]
        assert differences(a, {k: v for k, v in a.items() if k != key}) == [key]
