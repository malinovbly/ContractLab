"""Offline preflight. Deliberately no DNS or target HTTP probes."""

from typing import TypeVar
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from contractlab.adapters.models import (
    ConfigurationRevision,
    CredentialRevision,
    EnvironmentRevision,
    Project,
    Run,
    SpecRevision,
)
from contractlab.adapters.transport import TargetPolicy, safe_path, validate_target
from contractlab.domain.configuration import Configuration, mapped
from contractlab.domain.openapi import InputError, operations, resolve
from contractlab.settings import settings


def get_project(db: Session, project_id: UUID, *, mutable: bool = False) -> Project:
    from contractlab.api.auth import ApiError

    project = db.get(Project, project_id)
    if project is None:
        raise ApiError(404, "not_found", "Проект не найден")
    if mutable and project.archived_at:
        raise ApiError(409, "project_archived", "Проект архивирован")
    if mutable:
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:project,452004))"),
            {"project": str(project_id)},
        )
    return project


RevisionT = TypeVar(
    "RevisionT", SpecRevision, EnvironmentRevision, CredentialRevision, ConfigurationRevision, Run
)


def scoped[
    RevisionT: (SpecRevision, EnvironmentRevision, CredentialRevision, ConfigurationRevision, Run)
](db: Session, model: type[RevisionT], identifier: UUID, project_id: UUID) -> RevisionT:
    from contractlab.api.auth import ApiError

    row = db.scalar(select(model).where(model.id == identifier, model.project_id == project_id))
    if row is None:
        raise ApiError(422, "reference_scope", "Ссылка не принадлежит проекту")
    return row


def target_policies() -> list[TargetPolicy]:
    # Reload administrator policy on every use, rather than trusting an old run snapshot.
    import json
    import os
    from pathlib import Path

    cfg = json.loads(Path(os.environ["CONTRACTLAB_CONFIG"]).read_text(encoding="utf-8"))
    return [
        TargetPolicy(
            origin=p["origin"], prefix=p["prefix"], ips=tuple(p["ips"]), demo=p.get("demo", False)
        )
        for p in cfg["allowlist"]
    ]


def check_environment(url: str) -> None:
    cfg = settings()
    validate_target(
        url,
        target_policies(),
        mode=cfg.mode,
        demo_ports={cfg.ports["baseline"], cfg.ports["candidate"]},
    )


def preflight(db: Session, project_id: UUID, config: Configuration) -> dict:
    get_project(db, project_id, mutable=True)
    specs, environments = {}, {}
    for side in ["baseline", "candidate"]:
        spec = scoped(db, SpecRevision, getattr(config, side + "_spec"), project_id)
        environment = scoped(
            db, EnvironmentRevision, getattr(config, side + "_environment"), project_id
        )
        check_environment(environment.base_url)
        specs[side] = resolve(spec.document)
        environments[side] = environment
        for operation in config.operations:
            name = "GET " + operation.path
            if name not in spec.support or spec.support[name]:
                raise InputError(
                    "unsupported_operation",
                    message="Выбранная операция отсутствует или не поддерживается",
                )
            safe_path(environment.base_url, operation.path)
        actors = {o.actor for o in config.operations} | {m.actor for m in config.manual_cases}
        for actor in actors:
            if environment.auth_mode == "none":
                continue
            ref = config.credentials.get(side, {}).get(actor)
            if ref is None:
                raise InputError("missing_credentials", message="Не настроены actor credentials")
            credential = scoped(db, CredentialRevision, ref, project_id)
            if (
                credential.environment_id != environment.id
                or credential.actor != actor
                or credential.revoked_at
            ):
                raise InputError(
                    "credential_invalid",
                    message="Учётные данные отозваны или не соответствуют actor/среде",
                )
    for operation in config.operations:
        names = [
            p["name"]
            for p in operations(specs["baseline"])["GET " + operation.path]["parameters"]
            if p["in"] == "path"
        ]
        for side in ["baseline", "candidate"]:
            for name in names:
                if name not in operation.path_parameters:
                    raise InputError(
                        "missing_fixture", message="Для path parameter требуется явная фикстура"
                    )
                mapped(operation.path_parameters[name], config.fixtures, side)
        if names and not any(
            m.path == operation.path and 200 <= m.expected_status < 300 for m in config.manual_cases
        ):
            raise InputError(
                "known_success_required",
                message="Для object ID требуется известный успешный manual case",
            )
    for case in config.manual_cases:
        for side in ["baseline", "candidate"]:
            for value in [*case.path_parameters.values(), *case.query.values()]:
                mapped(value, config.fixtures, side)
    maximum = sum(o.positive + o.negative for o in config.operations) + len(config.manual_cases)
    if maximum == 0:
        raise InputError("zero_cases")
    return {
        "ready": True,
        "target_connection": "not_checked",
        "max_cases": maximum,
        "max_requests": maximum * 2,
        "method": "GET",
        "schema_version": 1,
    }
