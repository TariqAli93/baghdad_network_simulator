"""Failed trace keys are scoped to the exact candidate pool, and cannot fabricate a path gain."""
from types import SimpleNamespace

import pytest

from bns_studio.errors import ApiError
from bns_studio.services import objective_planning as op


def test_failed_trace_mapping_is_sector_and_carrier_aware(monkeypatch):
    bad, good = "a" * 64, "b" * 64
    candidates = [SimpleNamespace(station_id="S1"), SimpleNamespace(station_id="S2"),
                  SimpleNamespace(station_id="S3")]

    def sector(index, key):
        return SimpleNamespace(station=index, job=SimpleNamespace(key=lambda: key))

    monkeypatch.setattr(op.ws, "jobs", lambda *_: {
        "lte": [sector(0, bad), sector(1, good)],
        "nr": [sector(2, bad)],
    })
    cache = SimpleNamespace(has=lambda key: key == good)
    assert op.failed_trace_stations(None, candidates, [], [bad], cache) == {"S1": [bad], "S3": [bad]}
    assert op.failed_trace_stations(None, candidates, [], [good], cache) == {}
    assert op.failed_trace_stations(None, candidates, [], [], cache) == {}
    for keys in (["not-a-key"], [bad, bad], ["c" * 64]):
        with pytest.raises(ApiError) as err:
            op.failed_trace_stations(None, candidates, [], keys, cache)
        assert err.value.code == "invalid_failed_trace"
