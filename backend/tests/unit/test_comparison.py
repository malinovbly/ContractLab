from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from contractlab.domain.comparison import apply_exceptions, changes, compare_pair, normalize
from contractlab.domain.configuration import Configuration
from contractlab.domain.models import Coverage, Finding, release_gate
from contractlab.domain.openapi import InputError


def config(**extra):
    return Configuration(
        baseline_spec=uuid4(),
        candidate_spec=uuid4(),
        baseline_environment=uuid4(),
        candidate_environment=uuid4(),
        operations=[{"path": "/x", "positive": 1, "negative": 0}],
        **extra,
    )


def spec():
    return {
        "paths": {
            "/x": {
                "get": {
                    "responses": {
                        "200": {
                            "description": "ok",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {"updated_at": {"type": "string"}},
                                        "required": ["updated_at"],
                                    }
                                }
                            },
                        }
                    }
                }
            }
        }
    }


def response(body, status=200):
    return {"body": body, "status": status, "content_type": "application/json"}


@pytest.mark.parametrize(
    "right,rule",
    [
        ({}, "missing_property"),
        ({"updated_at": None}, "type_difference"),
        ({"updated_at": 1}, "type_difference"),
    ],
)
def test_ignore_cannot_hide_presence_type_or_schema(right, rule):
    cfg = config(
        ignore=[{"operation": "GET /x", "pointer": "/updated_at", "reason": "Динамическое время"}]
    )
    findings, defect = compare_pair(
        "GET /x",
        {"id": "a", "mode": "manual"},
        response({"updated_at": "today"}),
        response(right),
        spec(),
        spec(),
        cfg,
    )
    assert any(f.rule_id == rule for f in findings)
    assert any(f.category == "schema" for f in findings)
    assert not defect


def test_time_only_is_ignored_and_baseline_defect_is_incomplete():
    cfg = config(
        ignore=[{"operation": "GET /x", "pointer": "/updated_at", "reason": "Динамическое время"}]
    )
    findings, defect = compare_pair(
        "GET /x",
        {"id": "a", "mode": "manual"},
        response({"updated_at": "a"}),
        response({"updated_at": "b"}),
        spec(),
        spec(),
        cfg,
    )
    assert findings == [] and not defect
    findings, defect = compare_pair(
        "GET /x", {"id": "a", "mode": "manual"}, response({}), response({}), spec(), spec(), cfg
    )
    assert (
        defect
        and release_gate(
            cancelled=False, coverage=Coverage(1, 1), findings=findings, baseline_defect=defect
        )
        == "incomplete"
    )


def test_strict_types_and_missing_null():
    assert changes(True, 1) == [("", "type_difference")]
    assert changes({}, {"x": None}) == [("/x", "missing_property")]


def test_sort_requires_unique_existing_keys():
    cfg = config(
        sort=[
            {"operation": "GET /x", "pointer": "/items", "key": "id", "reason": "Порядок незначим"}
        ]
    )
    assert normalize({"items": [{"id": 2}, {"id": 1}]}, "GET /x", cfg)["items"] == [
        {"id": 1},
        {"id": 2},
    ]
    for items in [[{"id": 1}, {"id": 1}], [{}]]:
        with pytest.raises(InputError):
            normalize({"items": items}, "GET /x", cfg)


@pytest.mark.parametrize(
    "cancelled,coverage,expected",
    [
        (True, Coverage(1, 0), "cancelled"),
        (False, Coverage(), "incomplete"),
        (False, Coverage(1, 0), "incomplete"),
        (False, Coverage(1, 1, 1), "incomplete"),
        (False, Coverage(1, 1, 0, 1), "incomplete"),
        (False, Coverage(1, 1), "pass"),
    ],
)
def test_no_hidden_pass(cancelled, coverage, expected):
    assert release_gate(cancelled=cancelled, coverage=coverage, findings=[]) == expected


def test_access_is_not_suppressible_and_expiry_is_snapshot_based():
    time = datetime.now(UTC)
    cfg = config(
        exceptions=[
            {
                "operation": "GET /x",
                "pointer": "/p",
                "rule_id": "D03",
                "reason": "Согласовано командой",
                "author": "operator",
                "expires_at": time + timedelta(seconds=1),
            }
        ]
    )
    finding = Finding("contract", "D03", "GET /x", "/p", "breaking", "removed")
    accepted = apply_exceptions([finding], cfg, time)[0]
    assert accepted.accepted_reason
    assert not apply_exceptions([finding], cfg, time + timedelta(seconds=2))[0].accepted_reason
    access = Finding("access", "D03", "GET /x", "/p", "error", "Access denied")
    assert not apply_exceptions([access], cfg, time)[0].accepted_reason


def test_status_204_unknown_status_and_content_type_are_distinct():
    from contractlab.domain.comparison import validate_response

    document = {
        "paths": {
            "/x": {
                "get": {
                    "responses": {
                        "204": {"description": "empty"},
                        "200": {
                            "description": "json",
                            "content": {"application/json": {"schema": {"type": "string"}}},
                        },
                    }
                }
            }
        }
    }
    assert validate_response(document, "GET /x", 204, None, "") == []
    assert validate_response(document, "GET /x", 204, {}, "application/json") == ["body_for_204"]
    assert validate_response(document, "GET /x", 201, None, "") == ["status_undeclared"]
    assert validate_response(document, "GET /x", 200, "ok", "text/plain") == ["content_type"]
    assert validate_response(document, "GET /missing", 200, "ok", "application/json") == [
        "operation_missing"
    ]


def test_baseline_server_error_or_accepted_negative_never_passes():
    for status, mode in [(500, "manual"), (200, "negative")]:
        findings, defect = compare_pair(
            "GET /x",
            {"id": "case", "mode": mode},
            response({"updated_at": "now"}, status),
            response({"updated_at": "now"}, status),
            spec(),
            spec(),
            config(),
        )
        assert defect
        assert (
            release_gate(
                cancelled=False, coverage=Coverage(1, 1), findings=findings, baseline_defect=defect
            )
            == "incomplete"
        )


def test_owner_mismatch_or_missing_is_an_access_failure():
    case = {
        "id": "case",
        "mode": "manual",
        "owner_pointer": "/owner",
        "owner_value": "alice",
        "access": True,
    }
    for body in [{}, {"owner": "bob"}]:
        findings, defect = compare_pair(
            "GET /x", case, response(body), response(body), spec(), spec(), config()
        )
        assert defect and sum(f.rule_id == "owner_assertion" for f in findings) == 2


def test_array_order_length_and_comparison_budget_are_explicit():
    assert changes([1], [1, 2]) == [("", "array_length")]
    assert changes([1, 2], [2, 1]) == [("/0", "value_difference"), ("/1", "value_difference")]
    with pytest.raises(InputError, match="Некорректные данные") as error:
        changes({}, {str(index): index for index in range(201)})
    assert error.value.code == "comparison_budget"
    left = right = None
    for _ in range(42):
        left = {"child": left}
        right = {"child": right}
    with pytest.raises(InputError) as error:
        changes(left, right)
    assert error.value.code == "comparison_depth"
