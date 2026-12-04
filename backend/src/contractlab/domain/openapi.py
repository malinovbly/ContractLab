"""Bounded offline OpenAPI import. External references never reach a resolver."""

import copy
import hashlib
import json
import re
from collections.abc import Iterator
from typing import Any

import yaml
from openapi_spec_validator import validate
from yaml.tokens import AliasToken, AnchorToken, TagToken

MAX_UPLOAD = 2 * 1024 * 1024
METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}
UNSUPPORTED = {"oneOf", "anyOf", "allOf", "not", "discriminator", "pattern", "callbacks", "links"}


class InputError(ValueError):
    def __init__(self, code: str, pointer: str = "", message: str = "Некорректные данные"):
        super().__init__(message)
        self.code, self.pointer, self.message = code, pointer, message


def esc(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def canonical(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in out:
            raise InputError("duplicate_key", message="Ключи должны быть уникальными строками")
        out[key] = value
    return out


class StrictLoader(yaml.SafeLoader):
    pass


def yaml_mapping(loader: StrictLoader, node: Any) -> dict[str, Any]:
    return unique_pairs(
        [(loader.construct_object(k), loader.construct_object(v)) for k, v in node.value]
    )


StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, yaml_mapping)


def walk(value: Any, pointer: str = "", depth: int = 0) -> Iterator[tuple[str, Any]]:
    if depth > 40:
        raise InputError("depth_limit", pointer, "Превышена глубина 40")
    yield pointer, value
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise InputError("invalid_key", pointer)
            yield from walk(item, pointer + "/" + esc(key), depth + 1)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from walk(item, pointer + "/" + str(i), depth + 1)
    elif isinstance(value, str) and len(value.encode()) > 65536:
        raise InputError("scalar_limit", pointer)


def at(document: Any, pointer: str) -> Any:
    if pointer == "":
        return document
    if not pointer.startswith("/") or re.search(r"~(?![01])", pointer):
        raise InputError("invalid_pointer", pointer)
    current = document
    try:
        for part in pointer[1:].split("/"):
            key = part.replace("~1", "/").replace("~0", "~")
            current = current[int(key)] if isinstance(current, list) else current[key]
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise InputError("missing_pointer", pointer) from exc
    return current


def resolve(document: dict[str, Any]) -> dict[str, Any]:
    count = 0
    expanded_bytes = 0

    def expand(value: Any, stack: tuple[str, ...] = (), depth: int = 0) -> Any:
        nonlocal count, expanded_bytes
        count += 1
        expanded_bytes += len(value.encode("utf-8")) if isinstance(value, str) else 8
        if expanded_bytes > 8 * 1024 * 1024:
            raise InputError("reference_budget", message="Расширенная схема превышает 8 МиБ")
        if count > 5000 or depth > 40:
            raise InputError("reference_budget", message="Превышен бюджет ссылок")
        if isinstance(value, dict):
            if "$ref" in value:
                ref = value["$ref"]
                if not isinstance(ref, str) or not ref.startswith("#/"):
                    raise InputError("external_ref", message="Разрешены только внутренние ссылки")
                if ref in stack:
                    raise InputError("cyclic_ref", ref[1:])
                return expand(at(document, ref[1:]), (*stack, ref), depth + 1)
            return {k: expand(v, stack, depth + 1) for k, v in value.items()}
        if isinstance(value, list):
            return [expand(v, stack, depth + 1) for v in value]
        return value

    return expand(document)


def import_spec(raw: bytes, secrets: tuple[str, ...] = ()) -> dict[str, Any]:
    if len(raw) > MAX_UPLOAD:
        raise InputError("upload_limit", message="Спецификация больше 2 МиБ")
    try:
        text = raw.decode("utf-8-sig")
        if text.lstrip().startswith(("{", "[")):
            document = json.loads(
                text,
                object_pairs_hook=unique_pairs,
                parse_constant=lambda _: (_ for _ in ()).throw(InputError("invalid_number")),
            )
        else:
            tokens = yaml.scan(text)
            for token in tokens:
                if isinstance(token, (AliasToken, AnchorToken, TagToken)):
                    raise InputError(
                        "yaml_feature", message="YAML tags, anchors и aliases запрещены"
                    )
            document = yaml.load(text, Loader=StrictLoader)
    except InputError:
        raise
    except (ValueError, UnicodeError, yaml.YAMLError, RecursionError) as exc:
        raise InputError("parse_error", message="Не удалось разобрать JSON/YAML") from exc
    if not isinstance(document, dict) or not re.fullmatch(
        r"3\.0\.[0-9]+", str(document.get("openapi", ""))
    ):
        raise InputError("oas_version", "/openapi", "Поддерживается OpenAPI 3.0.x")

    def sensitive(value: str) -> bool:
        return any(
            secret and (value == secret or (len(secret) >= 8 and secret in value))
            for secret in secrets
        ) or bool(
            re.search(
                r"(?i)(bearer\s+[\w.\-]{8,}|canary[-_](token|pii)|-----BEGIN .*PRIVATE KEY)", value
            )
        )

    for pointer, value in walk(document):
        if (isinstance(value, str) and sensitive(value)) or (
            isinstance(value, dict) and any(sensitive(key) for key in value)
        ):
            raise InputError("sensitive_input", pointer, "Схема содержит конфиденциальное значение")
        if isinstance(value, dict) and "$ref" in value and not str(value["$ref"]).startswith("#/"):
            raise InputError("external_ref", pointer + "/$ref")
    expanded = resolve(document)
    try:
        validate(document)
    except Exception as exc:
        # Validator messages may contain uploaded values. Return only structural location.
        path = getattr(exc, "path", [])
        raise InputError(
            "invalid_openapi", "/" + "/".join(esc(str(x)) for x in path), "Невалидная OpenAPI-схема"
        ) from exc
    return {
        "document": document,
        "expanded": expanded,
        "hash": hashlib.sha256(raw).hexdigest(),
        "canonical_hash": digest(document),
        "support": support_report(expanded),
    }


def operations(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out = {}
    for path, item in document.get("paths", {}).items():
        for method in METHODS & item.keys():
            operation = copy.deepcopy(item[method])
            params = {(p["in"], p["name"]): p for p in item.get("parameters", [])}
            params.update({(p["in"], p["name"]): p for p in operation.get("parameters", [])})
            operation["parameters"] = list(params.values())
            operation.setdefault("security", document.get("security", []))
            operation["_path"] = path
            out[f"{method.upper()} {path}"] = operation
    return out


def support_report(document: dict[str, Any]) -> dict[str, list[str]]:
    report = {}
    for name, operation in operations(document).items():
        reasons = []
        if not name.startswith("GET "):
            reasons.append("execution_get_only")
        if operation.get("requestBody"):
            reasons.append("request_body")
        for pointer, value in walk(operation):
            if isinstance(value, dict):
                reasons.extend(pointer + "/" + k for k in UNSUPPORTED & value.keys())
                if "content" in value and any(k != "application/json" for k in value["content"]):
                    reasons.append(pointer + "/content")
            if pointer.endswith("/in") and value == "cookie":
                reasons.append(pointer)
        for p in operation["parameters"]:
            if p.get("schema", {}).get("type") in {"object", "array"}:
                reasons.append("complex_parameter")
            if p["in"] == "header":
                reasons.append("execution_header_parameter")
            if (
                p.get("style", "simple" if p["in"] == "path" else "form")
                != ("simple" if p["in"] == "path" else "form")
                or p.get("content")
                or p.get("allowReserved")
            ):
                reasons.append("parameter_serialization")
        for requirement in operation.get("security", []):
            for security_name in requirement:
                security = (
                    document.get("components", {}).get("securitySchemes", {}).get(security_name, {})
                )
                if not (
                    (
                        security.get("type") == "http"
                        and security.get("scheme", "").lower() == "bearer"
                    )
                    or (security.get("type") == "apiKey" and security.get("in") == "header")
                ):
                    reasons.append("unsupported_auth_scheme")
        for schema_pointer, node in walk(operation):
            if isinstance(node, dict):
                for keyword in ["multipleOf", "uniqueItems", "minProperties", "maxProperties"]:
                    if keyword in node:
                        reasons.append(schema_pointer + "/" + keyword)
        for code in operation.get("responses", {}):
            if code != "default" and not re.fullmatch(r"[1-5][0-9]{2}", str(code)):
                reasons.append("wildcard_status")
        report[name] = sorted(set(reasons))
    return report
