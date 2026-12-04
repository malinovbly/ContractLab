import copy
import json
from pathlib import Path

import pytest

from contractlab.domain.diff import contract_diff
from contractlab.domain.openapi import MAX_UPLOAD, InputError, at, import_spec

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def document():
    return json.loads((ROOT / "demo/specs/baseline.json").read_text())


@pytest.mark.parametrize(
    "raw,code",
    [
        (b'{"openapi":"3.0.3","openapi":"3.0.3"}', "duplicate_key"),
        (b"openapi: 3.0.3\nx: &a 1\ny: *a", "yaml_feature"),
        (b"!!python/object:os.system {}", "yaml_feature"),
        (b"openapi: 3.1.0", "oas_version"),
        (b'{"openapi":"3.0.3","x":NaN}', "invalid_number"),
        (b"{", "parse_error"),
    ],
)
def test_untrusted_parser_rejects(raw, code):
    with pytest.raises(InputError) as error:
        import_spec(raw)
    assert error.value.code == code


def test_upload_boundary(document):
    raw = json.dumps(document).encode()
    assert import_spec(raw + b" " * (MAX_UPLOAD - len(raw)))["document"]["openapi"] == "3.0.3"
    with pytest.raises(InputError, match="2 МиБ"):
        import_spec(raw + b" " * (MAX_UPLOAD + 1 - len(raw)))


def test_no_external_resolution(document, monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("DNS must not run")

    monkeypatch.setattr("socket.getaddrinfo", denied)
    document["components"]["schemas"]["Order"] = {"$ref": "https://169.254.169.254/latest"}
    with pytest.raises(InputError) as error:
        import_spec(json.dumps(document).encode())
    assert error.value.code == "external_ref"


def test_cycles_depth_and_sensitive_values(document):
    document["components"]["schemas"]["Order"] = {"$ref": "#/components/schemas/Order"}
    with pytest.raises(InputError) as error:
        import_spec(json.dumps(document).encode())
    assert error.value.code == "cyclic_ref"
    with pytest.raises(InputError):
        import_spec(json.dumps({"openapi": "3.0.3", "x": [[[[[]]]]]}).encode())
    document["components"]["schemas"]["Order"] = {
        "type": "string",
        "example": "Bearer test-secret-long",
    }
    with pytest.raises(InputError) as error:
        import_spec(json.dumps(document).encode())
    assert error.value.code == "sensitive_input"


def test_pointer_escapes():
    assert at({"a/b": {"~key": None}}, "/a~1b/~0key") is None
    for bad in ["/a~2b", "missing", "/not-found"]:
        with pytest.raises(InputError):
            at({}, bad)


def response_spec(schema):
    return {
        "openapi": "3.0.3",
        "info": {"title": "t", "version": "1"},
        "paths": {
            "/x": {
                "get": {
                    "responses": {
                        "200": {
                            "description": "ok",
                            "content": {"application/json": {"schema": schema}},
                        }
                    }
                }
            }
        },
    }


@pytest.mark.parametrize(
    "old,new,direction,rule",
    [
        ({"type": "number"}, {"type": "integer"}, "request", "D04"),
        ({"type": "integer"}, {"type": "number"}, "response", "D04"),
        (
            {"type": "string", "enum": ["a", "b"]},
            {"type": "string", "enum": ["a"]},
            "request",
            "D05",
        ),
        (
            {"type": "string", "enum": ["a"]},
            {"type": "string", "enum": ["a", "b"]},
            "response",
            "D05",
        ),
        ({"type": "integer", "minimum": 0}, {"type": "integer", "minimum": 1}, "request", "D07"),
        ({"type": "integer", "maximum": 10}, {"type": "integer", "maximum": 11}, "response", "D07"),
        ({"type": "string"}, {"type": "string", "nullable": True}, "response", "D07"),
        (
            {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]},
            {"type": "object", "properties": {}},
            "response",
            "D03",
        ),
        (
            {"type": "object", "properties": {"x": {"type": "string"}}},
            {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]},
            "request",
            "D02",
        ),
        ({"type": "object"}, {"type": "object", "additionalProperties": False}, "request", "D08"),
    ],
)
def test_directional_rules_and_reverse_counterexamples(old, new, direction, rule):
    before, after = response_spec(old), response_spec(new)
    if direction == "request":
        for spec, schema in [(before, old), (after, new)]:
            if schema.get("type") == "object":
                spec["paths"]["/x"]["get"]["requestBody"] = {
                    "content": {"application/json": {"schema": schema}}
                }
            else:
                spec["paths"]["/x"]["get"]["parameters"] = [
                    {"in": "query", "name": "x", "schema": schema}
                ]
            spec["paths"]["/x"]["get"]["responses"]["200"]["content"]["application/json"][
                "schema"
            ] = {"type": "string"}
    report = contract_diff(before, after)
    assert any(f.rule_id == rule for f in report.findings)
    reverse = contract_diff(after, before)
    assert not any(f.rule_id == rule and f.severity == "breaking" for f in reverse.findings)


def test_operation_matching_status_and_unknown():
    a = response_spec({"type": "string"})
    b = copy.deepcopy(a)
    b["paths"]["/x"]["get"]["responses"]["202"] = b["paths"]["/x"]["get"]["responses"].pop("200")
    assert {f.rule_id for f in contract_diff(a, b).findings} == {"D06"}
    assert contract_diff(a, {"paths": {}}).findings[0].rule_id == "D01"
    b = copy.deepcopy(a)
    b["paths"]["/x"]["get"]["responses"]["200"]["content"]["application/json"]["schema"] = {
        "oneOf": [{"type": "string"}, {"type": "integer"}]
    }
    assert contract_diff(a, b).gate == "incomplete"
    assert contract_diff(a, a, []).gate == "incomplete"


def test_demo_static_oracle():
    before = import_spec((ROOT / "demo/specs/baseline.json").read_bytes())["expanded"]
    broken = import_spec((ROOT / "demo/specs/candidate-broken.json").read_bytes())["expanded"]
    fixed = import_spec((ROOT / "demo/specs/candidate-fixed.json").read_bytes())["expanded"]
    oracle = json.loads((ROOT / "demo/expected-findings.json").read_text())
    report = contract_diff(before, broken)
    assert set(oracle["broken"]["static_required_rules"]) <= {f.rule_id for f in report.findings}
    assert report.gate == "regression"
    assert contract_diff(before, fixed).gate == "pass"
