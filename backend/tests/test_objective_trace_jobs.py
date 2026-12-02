"""Trace-only requests must not masquerade as recorded scientific runs."""
from types import SimpleNamespace

from bns_studio.jobs import requests, states
from bns_studio.jobs.supervisor import outcome


def test_trace_only_hash_does_not_collide_with_simulation():
    request = {"kind": "workspace_run", "experiment": {"experiment_id": "example"}, "carriers": ["nr"]}
    assert requests.input_hash(request) == requests.input_hash({**request, "trace_only": False})
    assert requests.input_hash(request) != requests.input_hash({**request, "trace_only": True})


def test_trace_only_completion_without_output_requires_completed_workload():
    run = SimpleNamespace(finished=True, output=None, request={"trace_only": True},
                          workload={"to_trace": 3}, done=3, total=3, cancelled=False, error=None)
    assert outcome(run) == (states.COMPLETED, None)
    run.done = 2
    assert outcome(run)[0] == states.FAILED
    run.done = 3
    run.request = {}
    assert outcome(run)[0] == states.FAILED
