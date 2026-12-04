import json
from pathlib import Path
from uuid import uuid4

from contractlab.adapters.generation import input_violations, materialize, wire_parameters
from contractlab.domain.configuration import Configuration
from contractlab.domain.openapi import canonical


def test_offline_materialization_roundtrip_and_negative_mapping(monkeypatch):
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv("PYTHONPATH", str(root / "backend/src"))
    document = json.loads((root / "demo/specs/baseline.json").read_text())
    cfg = Configuration.model_validate(
        {
            "baseline_spec": str(uuid4()),
            "candidate_spec": str(uuid4()),
            "baseline_environment": str(uuid4()),
            "candidate_environment": str(uuid4()),
            "operations": [{"path": "/orders", "positive": 3, "negative": 2}],
            "seed": 123,
        }
    )
    one = materialize(document, cfg)
    two = materialize(document, cfg)
    assert canonical(one) == canonical(two)
    assert {case["mode"] for case in one["cases"]} == {"positive", "negative"}
    for case in one["cases"]:
        for side in ["baseline", "candidate"]:
            violations = input_violations(case, document, cfg.fixtures, side)
            assert bool(violations) == (case["mode"] == "negative")
            assert violations == case["violations"][side]


def test_fixture_changes_do_not_resurrect_negative_case():
    document = {
        "paths": {
            "/orders/{id}": {
                "get": {
                    "parameters": [
                        {
                            "in": "path",
                            "name": "id",
                            "required": True,
                            "schema": {"type": "string", "minLength": 1},
                        }
                    ]
                }
            }
        }
    }
    case = {"path": "/orders/{id}", "path_parameters": {"id": "$fixture:order"}, "query": {}}
    fixtures = {"order": {"baseline": "b-1", "candidate": "c-2"}}
    assert input_violations(case, document, fixtures, "baseline") == []
    assert input_violations(case, document, fixtures, "candidate") == []
    assert wire_parameters(case, fixtures, "candidate") == ("/orders/c-2", {})
