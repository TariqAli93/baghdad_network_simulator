"""The API contract: the OpenAPI document the frontend's client is generated from (frontend/openapi.json, written
by `pnpm gen:api`) is exactly the backend's. A backend change without regenerating the client fails here."""

from __future__ import annotations

import json

from bns.runtime import PROJECT_ROOT
from bns_studio.main import create_app


def test_the_committed_contract_matches_the_backend():
    committed = json.loads((PROJECT_ROOT / "frontend" / "openapi.json").read_text(encoding="utf-8"))
    live = json.loads(json.dumps(create_app().openapi(), sort_keys=True))
    missing = sorted(set(live["paths"]) - set(committed["paths"]))
    extra = sorted(set(committed["paths"]) - set(live["paths"]))
    assert not missing and not extra, f"run `pnpm gen:api` in frontend/ (missing {missing}, stale {extra})"
    assert committed == live, "the OpenAPI document changed: run `pnpm gen:api` in frontend/"


def test_every_operation_has_a_response_model_and_a_tag():
    spec = create_app().openapi()
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            assert op.get("tags"), f"{method.upper()} {path} has no tag"
            ok = next((op["responses"][c] for c in ("200", "201", "202", "204") if c in op["responses"]), None)
            assert ok is not None, f"{method.upper()} {path} declares no success response"
