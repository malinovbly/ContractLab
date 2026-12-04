"""Validate raw responses and assertions before deterministic value normalization."""

import copy
from dataclasses import replace
from datetime import datetime
from itertools import islice
from typing import Any

from openapi_schema_validator import OAS30ReadValidator

from contractlab.domain.configuration import Configuration
from contractlab.domain.models import Finding
from contractlab.domain.openapi import InputError, at, canonical, esc, operations, walk


def validate_response(
    document: dict, operation: str, status: int, body: Any, content_type: str
) -> list[str]:
    definition = operations(document).get(operation)
    if definition is None:
        return ["operation_missing"]
    responses = definition["responses"]
    schema_response = responses.get(str(status), responses.get("default"))
    if schema_response is None:
        return ["status_undeclared"]
    if status == 204:
        return [] if body is None else ["body_for_204"]
    content = schema_response.get("content", {})
    if content_type != "application/json" or "application/json" not in content:
        return ["content_type"]
    schema = content["application/json"].get("schema", {})
    errors = list(islice(OAS30ReadValidator(schema).iter_errors(body), 201))
    if len(errors) > 200:
        raise InputError("validation_budget")
    return sorted(
        {
            "/" + "/".join(esc(str(x)) for x in error.path) + ":" + str(error.validator)
            for error in errors
        }
    )


def json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def changes(left: Any, right: Any, pointer: str = "") -> list[tuple[str, str]]:
    if len(pointer.split("/")) > 40:
        raise InputError("comparison_depth")
    if json_type(left) != json_type(right):
        return [(pointer, "type_difference")]
    if isinstance(left, dict):
        result = [
            (pointer + "/" + esc(k), "missing_property") for k in sorted(left.keys() ^ right.keys())
        ]
        for key in sorted(left.keys() & right.keys()):
            result.extend(changes(left[key], right[key], pointer + "/" + esc(key)))
            if len(result) > 200:
                raise InputError("comparison_budget")
        if len(result) > 200:
            raise InputError("comparison_budget")
        return result
    if isinstance(left, list):
        if len(left) != len(right):
            return [(pointer, "array_length")]
        result = [
            diff
            for i, (a, b) in enumerate(zip(left, right, strict=True))
            for diff in changes(a, b, pointer + "/" + str(i))
        ]
        if len(result) > 200:
            raise InputError("comparison_budget")
        return result
    return [] if left == right else [(pointer, "value_difference")]


def normalize(body: Any, operation: str, config: Configuration) -> Any:
    result = copy.deepcopy(body)
    for rule in config.sort:
        if rule.operation != operation:
            continue
        array = at(result, rule.pointer)
        if not isinstance(array, list) or any(
            not isinstance(x, dict) or rule.key not in x for x in array
        ):
            raise InputError("sort_key_missing", rule.pointer)
        keys = [canonical(item[rule.key]) for item in array]
        if len(set(keys)) != len(keys):
            raise InputError("sort_key_duplicate", rule.pointer)
        array.sort(key=lambda item: canonical(item[rule.key]))
    return result


def compare_pair(
    operation: str,
    case: dict,
    baseline: dict,
    candidate: dict,
    old_spec: dict,
    new_spec: dict,
    config: Configuration,
) -> tuple[list[Finding], bool]:
    findings = []
    baseline_defect = False
    for side, response, spec in [
        ("baseline", baseline, old_spec),
        ("candidate", candidate, new_spec),
    ]:
        errors = validate_response(
            spec, operation, response["status"], response["body"], response["content_type"]
        )
        if side == "candidate":
            errors += [
                "baseline_compatibility:" + e
                for e in validate_response(
                    old_spec,
                    operation,
                    response["status"],
                    response["body"],
                    response["content_type"],
                )
            ]
        if response["status"] >= 500:
            errors.append("server_error")
        if case["mode"] == "negative" and response["status"] < 400:
            errors.append("negative_input_accepted")
        for error in sorted(set(errors)):
            findings.append(
                Finding(
                    "schema",
                    "response_schema",
                    operation,
                    error,
                    "error",
                    "Ответ не соответствует контракту",
                    side,
                    case["id"],
                    expected="valid_response",
                    observed=error,
                )
            )
            baseline_defect |= side == "baseline"
        expected = case.get("expected_status")
        if expected is not None and response["status"] != expected:
            category = "access" if case.get("access") else "assertion"
            findings.append(
                Finding(
                    category,
                    "expected_status",
                    operation,
                    "/status",
                    "error",
                    f"Ожидался статус {expected}; получен {response['status']}",
                    side,
                    case["id"],
                    expected=expected,
                    observed=response["status"],
                )
            )
            baseline_defect |= side == "baseline"
        if case.get("owner_pointer") and response["status"] < 300:
            try:
                owner_valid = at(response["body"], case["owner_pointer"]) == case["owner_value"]
            except InputError:
                owner_valid = False
            if not owner_valid:
                findings.append(
                    Finding(
                        "access",
                        "owner_assertion",
                        operation,
                        case["owner_pointer"],
                        "error",
                        "Не выполнена проверка владельца",
                        side,
                        case["id"],
                    )
                )
                baseline_defect |= side == "baseline"
    if baseline["status"] != candidate["status"]:
        severity = (
            "warning"
            if case["mode"] == "negative"
            and baseline["status"] >= 400
            and candidate["status"] >= 400
            else "error"
        )
        findings.append(
            Finding(
                "behavior",
                "status_difference",
                operation,
                "/status",
                severity,
                f"Статусы: baseline {baseline['status']}, candidate {candidate['status']}",
                case_id=case["id"],
            )
        )
    # Ignore rules filter only scalar value changes. Presence and JSON type remain strict.
    left, right = (
        normalize(baseline["body"], operation, config),
        normalize(candidate["body"], operation, config),
    )
    ignored = {r.pointer for r in config.ignore if r.operation == operation}
    public_keys = {
        key
        for document in [old_spec, new_spec]
        for _, node in walk(document)
        if isinstance(node, dict) and "properties" in node
        for key in node["properties"]
    }
    for pointer, rule in changes(left, right):
        if rule == "value_difference" and pointer in ignored:
            continue
        if case["mode"] == "negative" and baseline["status"] >= 400 and candidate["status"] >= 400:
            severity = "warning"
        else:
            severity = "error"
        safe_pointer = "/".join(
            part
            if part.isdigit()
            or part.replace("~1", "/").replace("~0", "~") in public_keys
            or not part
            else "[redacted-key]"
            for part in pointer.split("/")
        )
        findings.append(
            Finding(
                "behavior",
                rule,
                operation,
                safe_pointer,
                severity,
                "Ответы двух сред различаются; значения скрыты",
                case_id=case["id"],
            )
        )
    return findings, baseline_defect


def apply_exceptions(
    findings: list[Finding], config: Configuration, started_at: datetime
) -> list[Finding]:
    output = []
    for finding in findings:
        eligible = finding.category == "contract" or (
            finding.category == "behavior" and finding.rule_id == "value_difference"
        )
        accepted = next(
            (
                rule.reason
                for rule in config.exceptions
                if eligible
                and rule.expires_at > started_at
                and rule.rule_id == finding.rule_id
                and rule.operation == finding.operation
                and rule.pointer == finding.pointer
            ),
            None,
        )
        output.append(replace(finding, accepted_reason=accepted))
    return output
