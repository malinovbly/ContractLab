"""Schemathesis creates inputs once, offline, in a bounded subprocess."""

import importlib.metadata
import json
import os
import re
import subprocess
import sys
from typing import Any
from urllib.parse import quote

from openapi_schema_validator import OAS30WriteValidator

from contractlab.adapters.process_limits import generation_job
from contractlab.domain.configuration import Configuration, mapped
from contractlab.domain.openapi import InputError, canonical, digest, operations


def wire_parameters(case: dict, fixtures: dict, side: str) -> tuple[str, dict]:
    path = case["path"]
    for name, value in case.get("path_parameters", {}).items():
        physical = mapped(value, fixtures, side)
        path = path.replace("{" + name + "}", quote(str(physical), safe=""))
    if "{" in path or "}" in path:
        raise InputError("missing_path_parameter")
    query = {name: mapped(value, fixtures, side) for name, value in case.get("query", {}).items()}
    return path, query


def input_violations(case: dict, document: dict, fixtures: dict, side: str) -> list[str]:
    operation = operations(document)["GET " + case["path"]]
    _, query = wire_parameters(case, fixtures, side)
    params = {
        key: mapped(value, fixtures, side) for key, value in case.get("path_parameters", {}).items()
    }
    errors = []
    for parameter in operation["parameters"]:
        location, name = parameter["in"], parameter["name"]
        if location not in {"path", "query"}:
            continue  # Authentication header is provided by the actor slot, never fuzzed.
        data = params if location == "path" else query
        if name not in data:
            if parameter.get("required"):
                errors.append(f"/{location}/{name}:required")
            continue
        schema = parameter.get("schema", {})
        value = data[name]
        # Validate what scalar serialization actually sends, with OAS primitive coercion.
        wire = str(value).lower() if isinstance(value, bool) else str(value)
        try:
            if schema.get("type") == "integer":
                value = int(wire) if re.fullmatch(r"-?[0-9]+", wire) else wire
            elif schema.get("type") == "number":
                value = float(wire)
            elif schema.get("type") == "boolean":
                value = {"true": True, "false": False}.get(wire, wire)
            else:
                value = wire
        except ValueError, OverflowError:
            value = wire
        errors.extend(
            f"/{location}/{name}:{e.validator}"
            for e in OAS30WriteValidator(schema).iter_errors(value)
        )
    return sorted(set(errors))


def materialize(document: dict, config: Configuration) -> dict[str, Any]:
    # Launch the same interpreter and module; no user text enters command arguments.
    process = subprocess.Popen(
        [sys.executable, "-m", "contractlab.adapters.generation", "child"],
        text=True,
        encoding="utf-8",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, "PYTHONHASHSEED": "0", "PYTHONIOENCODING": "utf-8"},
    )
    try:
        with generation_job(process.pid):
            output, _ = process.communicate(
                canonical({"document": document, "configuration": config.model_dump(mode="json")}),
                timeout=30,
            )
    except BaseException:
        process.kill()
        process.wait()
        raise
    if process.returncode or len(output.encode()) > 4 * 1024 * 1024:
        raise InputError("generation_failed", message="Генератор не смог подготовить набор")
    try:
        manifest = json.loads(output)
    except ValueError as exc:
        raise InputError("generation_failed") from exc
    if len(manifest["cases"]) > config.max_cases:
        raise InputError("case_budget")
    return manifest


def collect_strategy(
    strategy: Any, config: Configuration, operation: Any, mode: str, quota: int, document: dict
) -> dict[str, dict]:
    from hypothesis import HealthCheck, Phase, given, seed, settings

    collected: dict[str, dict] = {}

    @seed(config.seed)
    @settings(
        max_examples=max(10, quota * 3),
        database=None,
        deadline=None,
        phases=[Phase.generate],
        suppress_health_check=list(HealthCheck),
    )
    @given(strategy)
    def collect(case: Any) -> None:
        if len(collected) >= quota:
            return
        if case.cookies:
            return  # Header/cookie fuzzing is outside the approved safe subset.
        parameters = dict(case.path_parameters or {})
        if mode == "positive":
            parameters.update(operation.path_parameters)
        logical: dict[str, Any] = {
            "path": operation.path,
            "path_parameters": parameters,
            "query": dict(case.query or {}),
            "actor": operation.actor,
            "mode": mode,
            "method": "GET",
        }
        if any(isinstance(v, (list, dict)) or v is None for v in logical["query"].values()):
            return
        try:
            violations = {
                side: input_violations(logical, document, config.fixtures, side)
                for side in ["baseline", "candidate"]
            }
        except ValueError, InputError:
            return
        if mode == "positive" and any(violations.values()):
            return
        if mode == "negative" and not all(violations.values()):
            return
        logical["violations"] = violations
        logical["id"] = digest(logical)[:32]
        collected[logical["id"]] = logical

    collect()
    return collected


def generate(document: dict, config: Configuration) -> dict[str, Any]:
    import schemathesis

    schema = schemathesis.openapi.from_dict(document)
    cases: list[dict] = []
    notes: list[dict[str, Any]] = []
    for operation in config.operations:
        definition = schema[operation.path]["GET"]
        for mode, quota in [("positive", operation.positive), ("negative", operation.negative)]:
            if quota == 0:
                continue
            collected: dict[str, dict] = {}
            generation_mode = (
                schemathesis.GenerationMode.POSITIVE
                if mode == "positive"
                else schemathesis.GenerationMode.NEGATIVE
            )
            # Fix path fixtures only for positive generation. Reclassify both mapped sides below.
            physical_paths = (
                {
                    k: mapped(v, config.fixtures, "baseline")
                    for k, v in operation.path_parameters.items()
                }
                if mode == "positive"
                else None
            )
            strategy = definition.as_strategy(
                generation_mode=generation_mode, path_parameters=physical_paths
            )

            try:
                collected = collect_strategy(strategy, config, operation, mode, quota, document)
            except Exception as exc:
                # Only an impossible negative strategy is an expected coverage note.
                if mode == "negative" and type(exc).__name__ in {
                    "SkipTest",
                    "InvalidArgument",
                    "Unsatisfiable",
                }:
                    notes.append(
                        {
                            "operation": "GET " + operation.path,
                            "mode": mode,
                            "reason": "no_safe_negative_case",
                        }
                    )
                else:
                    raise
            cases.extend(collected.values())
            if len(collected) < quota:
                notes.append(
                    {
                        "operation": "GET " + operation.path,
                        "mode": mode,
                        "reason": "deduplicated_or_no_safe_case",
                        "actual": len(collected),
                        "requested_max": quota,
                    }
                )
    for manual in config.manual_cases:
        logical = manual.model_dump(exclude_none=True)
        logical["mode"] = "manual"
        logical["violations"] = {
            side: input_violations(logical, document, config.fixtures, side)
            for side in ["baseline", "candidate"]
        }
        logical["id"] = digest(logical)[:32]
        cases.append(logical)
    deduplicated = {case["id"]: case for case in cases}
    if not deduplicated:
        raise InputError("zero_cases")
    return {
        "schema_version": 1,
        "seed": config.seed,
        "engine": {
            name: importlib.metadata.version(name) for name in ["schemathesis", "hypothesis"]
        },
        "fixtures": config.fixtures,
        "cases": list(deduplicated.values()),
        "generation_notes": notes,
    }


def deny_network(event: str, args: tuple) -> None:
    if event.startswith("socket.") and event != "socket.gethostname":
        raise RuntimeError("Generation network access is forbidden")


if __name__ == "__main__" and sys.argv[1:] == ["child"]:
    payload = json.loads(sys.stdin.buffer.read(4 * 1024 * 1024))
    # Import before hook; schema parsing/generation cannot create sockets or resolve DNS.
    import hypothesis  # noqa: F401
    import schemathesis  # noqa: F401

    sys.addaudithook(deny_network)
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (29, 29))
        resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    result = generate(payload["document"], Configuration.model_validate(payload["configuration"]))
    sys.stdout.buffer.write(canonical(result).encode("utf-8"))
