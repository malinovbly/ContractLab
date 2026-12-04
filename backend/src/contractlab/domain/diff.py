"""Directional compatibility: old clients consume the new API (D01–D08)."""

import re
from typing import Any

from contractlab.domain.models import Coverage, Finding, Report
from contractlab.domain.openapi import esc, operations, support_report


def contract_diff(
    old: dict[str, Any], new: dict[str, Any], selected: list[str] | None = None
) -> Report:
    before, after = operations(old), operations(new)
    scope = list(dict.fromkeys(selected if selected is not None else before.keys()))
    report = Report(mode="contract-only", coverage=Coverage(selected=len(scope)))
    old_support, new_support = support_report(old), support_report(new)

    def emit(
        rule: str, operation: str, pointer: str, message: str, severity: str = "breaking"
    ) -> None:
        report.findings.append(Finding("contract", rule, operation, pointer, severity, message))

    def compare_schema(a: dict, b: dict, direction: str, op: str, ptr: str, depth: int = 0) -> None:
        if depth > 40:
            emit("unsupported", op, ptr, "Превышена глубина анализа", "needs_review")
            return
        request = direction == "request"
        ta, tb = a.get("type"), b.get("type")
        if ta != tb:
            if ta == "integer" and tb == "number":
                if not request:
                    emit(
                        "D04",
                        op,
                        ptr + "/type",
                        "Output integer → number расширяет множество ответов",
                    )
            elif ta == "number" and tb == "integer":
                if request:
                    emit(
                        "D04", op, ptr + "/type", "Input number → integer сужает множество запросов"
                    )
            else:
                emit(
                    "D04",
                    op,
                    ptr + "/type",
                    "Изменён тип; включение множеств не доказано",
                    "needs_review",
                )
        if "enum" in a or "enum" in b:
            # Typed canonical tokens keep JSON true distinct from JSON 1.
            from contractlab.domain.openapi import canonical

            ea = {canonical(x) for x in a.get("enum", [])}
            eb = {canonical(x) for x in b.get("enum", [])}
            if request:
                bad = "enum" in b and ("enum" not in a or not ea <= eb)
            else:
                bad = "enum" in a and ("enum" not in b or not eb <= ea)
            if bad:
                emit(
                    "D05",
                    op,
                    ptr + "/enum",
                    "Сужен input enum" if request else "Расширен output enum",
                )
        nullable_a, nullable_b = bool(a.get("nullable")), bool(b.get("nullable"))
        if (request and nullable_a and not nullable_b) or (
            not request and not nullable_a and nullable_b
        ):
            emit(
                "D07",
                op,
                ptr + "/nullable",
                "Изменена допустимость null в несовместимом направлении",
            )
        for key, lower in [
            ("minimum", True),
            ("maximum", False),
            ("minLength", True),
            ("maxLength", False),
            ("minItems", True),
            ("maxItems", False),
        ]:
            va, vb = a.get(key), b.get(key)
            narrowing = vb is not None and (va is None or (vb > va if lower else vb < va))
            widening = va is not None and (vb is None or (vb < va if lower else vb > va))
            if (request and narrowing) or (not request and widening):
                emit("D07", op, ptr + "/" + key, "Изменены границы в несовместимом направлении")
        for key in ["exclusiveMinimum", "exclusiveMaximum"]:
            if a.get(key, False) != b.get(key, False):
                if (request and b.get(key)) or (not request and a.get(key)):
                    emit("D07", op, ptr + "/" + key, "Изменена строгость числовой границы")
        for key in ["readOnly", "writeOnly", "additionalProperties"]:
            if a.get(key, True if key == "additionalProperties" else False) != b.get(
                key, True if key == "additionalProperties" else False
            ):
                severity = (
                    "breaking"
                    if request and key == "additionalProperties" and b.get(key) is False
                    else "needs_review"
                )
                emit("D08", op, ptr + "/" + key, "Изменена семантика " + key, severity)
        pa, pb = a.get("properties", {}), b.get("properties", {})
        ra, rb = set(a.get("required", [])), set(b.get("required", []))
        if request:
            for key in rb - ra:
                if not pb.get(key, {}).get("readOnly"):
                    emit(
                        "D02",
                        op,
                        ptr + "/properties/" + esc(key),
                        "Добавлен обязательный input property",
                    )
        else:
            for key in pa:
                if pa[key].get("writeOnly"):
                    continue
                if key not in pb or (key in ra and key not in rb):
                    emit(
                        "D03",
                        op,
                        ptr + "/properties/" + esc(key),
                        "Удалено поле ответа или гарантия required",
                        "breaking" if key in ra else "warning",
                    )
        for key in pa.keys() & pb.keys():
            if (request and pa[key].get("readOnly")) or (not request and pa[key].get("writeOnly")):
                continue
            compare_schema(
                pa[key], pb[key], direction, op, ptr + "/properties/" + esc(key), depth + 1
            )
        if "items" in a and "items" in b:
            compare_schema(a["items"], b["items"], direction, op, ptr + "/items", depth + 1)

    for name in scope:
        if name not in before:
            report.coverage.errors += 1
            emit("scope", name, "", "Операция отсутствует в baseline", "error")
            continue
        canonical_path = re.sub(r"\{[^}]+\}", "{}", name)
        matches = [key for key in after if re.sub(r"\{[^}]+\}", "{}", key) == canonical_path]
        if not matches:
            report.coverage.executed += 1
            emit(
                "D01", name, "/paths/" + esc(before[name]["_path"]), "Удалены path или HTTP method"
            )
            continue
        if len(matches) != 1:
            report.coverage.errors += 1
            emit("ambiguous_operation", name, "", "Неоднозначный canonical path", "needs_review")
            continue
        match = matches[0]
        # Non-GET affects execution coverage only; it can still be analyzed statically.
        unsupported = [
            x
            for x in old_support[name] + new_support[match]
            if x not in {"execution_get_only", "request_body", "execution_header_parameter"}
        ]
        if unsupported:
            report.coverage.skipped += 1
            emit(
                "unsupported",
                name,
                unsupported[0],
                "Операция вне поддержанного static-поднабора",
                "needs_review",
            )
            continue
        report.coverage.executed += 1
        a, b = before[name], after[match]
        base = "/paths/" + esc(b["_path"]) + "/" + name.split()[0].lower()
        if a.get("security", []) != b.get("security", []):
            emit(
                "D08",
                name,
                base + "/security",
                "Изменены требования аутентификации",
                "needs_review",
            )
        if a["_path"] != b["_path"]:
            emit(
                "operation_match",
                name,
                base,
                "Path parameter переименован; сопоставление по позиции",
                "warning",
            )

        def param_key(p: dict, path: str) -> tuple[str, str]:
            if p["in"] == "path":
                names = re.findall(r"\{([^}]+)\}", path)
                return p["in"], str(names.index(p["name"])) if p["name"] in names else p["name"]
            return p["in"], p["name"]

        ap = {param_key(p, a["_path"]): p for p in a["parameters"]}
        bp = {param_key(p, b["_path"]): p for p in b["parameters"]}
        for key, p in bp.items():
            ptr = base + "/parameters/" + str(b["parameters"].index(p))
            if p.get("required") and (key not in ap or not ap[key].get("required")):
                emit("D02", name, ptr, "Добавлен обязательный parameter")
            if key in ap:
                compare_schema(
                    ap[key].get("schema", {}), p.get("schema", {}), "request", name, ptr + "/schema"
                )
        ar, br = a.get("requestBody", {}), b.get("requestBody", {})
        if br.get("required") and not ar.get("required"):
            emit("D02", name, base + "/requestBody", "Добавлено обязательное тело запроса")
        for media in ar.get("content", {}).keys() & br.get("content", {}).keys():
            compare_schema(
                ar["content"][media].get("schema", {}),
                br["content"][media].get("schema", {}),
                "request",
                name,
                base + "/requestBody/content/" + esc(media) + "/schema",
            )
        statuses_a, statuses_b = a.get("responses", {}), b.get("responses", {})
        for code in statuses_a.keys() - statuses_b.keys():
            emit("D06", name, base + "/responses/" + str(code), "Удалён объявленный HTTP status")
        for code in statuses_b.keys() - statuses_a.keys():
            emit(
                "D06",
                name,
                base + "/responses/" + str(code),
                "Добавлен HTTP status",
                "needs_review" if str(code).startswith("2") else "warning",
            )
        for code in statuses_a.keys() & statuses_b.keys():
            ma, mb = statuses_a[code].get("content", {}), statuses_b[code].get("content", {})
            ptr = base + "/responses/" + str(code) + "/content"
            if "application/json" in ma and "application/json" not in mb:
                emit("D01", name, ptr, "Удалён JSON response media type")
            if "application/json" in ma and "application/json" in mb:
                compare_schema(
                    ma["application/json"].get("schema", {}),
                    mb["application/json"].get("schema", {}),
                    "response",
                    name,
                    ptr + "/application~1json/schema",
                )
    if not scope or report.coverage.skipped or report.coverage.errors:
        report.gate = "incomplete"
    elif any(f.severity in {"breaking", "needs_review", "error"} for f in report.findings):
        report.gate = "regression"
    else:
        report.gate = "pass"
    return report
