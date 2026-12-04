"""Project-scoped control operations. DTOs never serialize ORM secret columns."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Header, Query, Response, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import Field, SecretStr
from sqlalchemy import func, select

from contractlab.adapters.crypto import decrypt, encrypt
from contractlab.adapters.database import transaction
from contractlab.adapters.importer import parse_upload
from contractlab.adapters.models import (
    ConfigurationRevision,
    CredentialRevision,
    EnvironmentRevision,
    FindingRecord,
    IdempotencyRecord,
    Observation,
    Project,
    Run,
    SpecRevision,
    TestCase,
    now,
)
from contractlab.api.auth import ApiError, identity, operator
from contractlab.api.dto import (
    ConfigurationOut,
    CredentialOut,
    EnvironmentOut,
    Page,
    ProjectOut,
    ReportOut,
    RunOut,
    SpecOut,
)
from contractlab.application.configuration import check_environment, get_project, preflight, scoped
from contractlab.application.runs import ACTIVE, cancel, submit
from contractlab.domain.configuration import DTO, Configuration
from contractlab.domain.diff import contract_diff
from contractlab.domain.openapi import MAX_UPLOAD, InputError, digest, resolve
from contractlab.settings import settings

router = APIRouter(prefix="/api/v1", dependencies=[Depends(identity)])


class ProjectInput(DTO):
    name: str = Field(min_length=1, max_length=120)


class ProjectPatch(DTO):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    archived: bool | None = None


def project_dto(row: Project) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "created_at": row.created_at,
        "archived_at": row.archived_at,
    }


def run_dto(row: Run) -> dict:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "config_id": row.config_id,
        "status": row.status,
        "gate": row.gate,
        "coverage": row.coverage,
        "created_at": row.created_at,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
        "parent_run_id": row.parent_run_id,
        "manifest_digest": row.manifest_digest,
        "snapshot": row.snapshot,
        "report": row.report,
        "cancel_requested": row.cancel_requested,
        "mode": "release-check",
    }


@router.get("/installation")
def installation_info() -> dict:
    cfg = settings()
    return {
        "mode": cfg.mode,
        "version": "0.1.0",
        "retention_days": cfg.retention_days,
        "retention_runs": cfg.retention_runs,
        "allowed_targets": [p["origin"] for p in cfg.allowlist],
    }


@router.get("/projects", response_model=Page[ProjectOut])
def projects(
    offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100)
) -> dict:
    with transaction() as db:
        return {
            "items": [
                project_dto(p)
                for p in db.scalars(
                    select(Project).order_by(Project.created_at.desc()).offset(offset).limit(limit)
                )
            ],
            "total": db.scalar(select(func.count()).select_from(Project)),
        }


@router.post(
    "/projects", dependencies=[Depends(operator)], status_code=201, response_model=ProjectOut
)
def create_project(payload: ProjectInput) -> dict:
    with transaction() as db:
        row = Project(name=payload.name.strip())
        if not row.name:
            raise InputError("project_name")
        db.add(row)
        db.flush()
        return project_dto(row)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def project_detail(project_id: UUID) -> dict:
    with transaction() as db:
        row = get_project(db, project_id)
        result = project_dto(row)
        latest = db.scalar(
            select(Run).where(Run.project_id == project_id).order_by(Run.created_at.desc()).limit(1)
        )
        result["latest_run"] = run_dto(latest) if latest else None
        return result


@router.patch("/projects/{project_id}", dependencies=[Depends(operator)], response_model=ProjectOut)
def update_project(project_id: UUID, payload: ProjectPatch) -> dict:
    with transaction() as db:
        row = get_project(db, project_id)
        if payload.name is not None:
            row.name = payload.name.strip()
            if not row.name:
                raise InputError("project_name")
        if payload.archived is not None:
            row.archived_at = now() if payload.archived else None
        return project_dto(row)


@router.delete("/projects/{project_id}", dependencies=[Depends(operator)])
def delete_project(project_id: UUID, confirm: str = Query(max_length=120)) -> dict:
    with transaction() as db:
        row = get_project(db, project_id)
        if confirm != row.name:
            raise ApiError(409, "confirmation_required", "Введите имя проекта для удаления")
        if db.scalar(
            select(Run.id).where(Run.project_id == project_id, Run.status.in_(ACTIVE)).limit(1)
        ):
            raise ApiError(409, "active_run", "Нельзя удалить проект с активным прогоном")
        db.delete(row)
    return {"status": "deleted"}


@router.post(
    "/projects/{project_id}/specs",
    dependencies=[Depends(operator)],
    status_code=201,
    response_model=SpecOut,
)
async def upload_spec(project_id: UUID, file: Annotated[UploadFile, File()]) -> dict:
    raw = await file.read(MAX_UPLOAD + 1)
    with transaction() as db:
        get_project(db, project_id, mutable=True)
        known_credentials = tuple(
            decrypt(row.ciphertext)
            for row in db.scalars(
                select(CredentialRevision).where(CredentialRevision.project_id == project_id)
            )
        )
    try:
        parsed = await parse_upload(
            raw,
            secrets=known_credentials
            + tuple(
                settings().secret(name)
                for name in [
                    "demo-alice",
                    "demo-bob",
                    "demo-admin",
                    "master-key",
                    "operator-password",
                    "db-password",
                ]
            ),
        )
    finally:
        await file.close()
    with transaction() as db:
        get_project(db, project_id, mutable=True)
        row = SpecRevision(
            project_id=project_id,
            label=parsed["document"]["info"]["version"][:100],
            digest=parsed["hash"],
            document=parsed["document"],
            support=parsed["support"],
        )
        db.add(row)
        db.flush()
        return {
            "id": row.id,
            "label": row.label,
            "hash": row.digest,
            "support": row.support,
            "created_at": row.created_at,
        }


@router.get("/projects/{project_id}/specs", response_model=list[SpecOut])
def specs(project_id: UUID) -> list[dict]:
    with transaction() as db:
        get_project(db, project_id)
        return [
            {
                "id": row.id,
                "label": row.label,
                "hash": row.digest,
                "support": row.support,
                "created_at": row.created_at,
            }
            for row in db.scalars(
                select(SpecRevision)
                .where(SpecRevision.project_id == project_id)
                .order_by(SpecRevision.created_at.desc())
                .limit(100)
            )
        ]


class SpecPair(DTO):
    baseline_spec: UUID
    candidate_spec: UUID
    selected: list[str] | None = Field(default=None, max_length=20)


@router.post("/projects/{project_id}/contract-diffs", response_model=ReportOut)
def diff(project_id: UUID, payload: SpecPair) -> dict:
    with transaction() as db:
        get_project(db, project_id)
        old = scoped(db, SpecRevision, payload.baseline_spec, project_id)
        new = scoped(db, SpecRevision, payload.candidate_spec, project_id)
        return contract_diff(
            resolve(old.document), resolve(new.document), payload.selected
        ).to_dict()


class EnvironmentInput(DTO):
    label: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=2048)
    auth_mode: str = Field(default="bearer", pattern=r"^(none|bearer|api-key)$")
    auth_header: str = Field(default="Authorization", pattern=r"^[A-Za-z0-9-]{1,100}$")


@router.post(
    "/projects/{project_id}/environments",
    dependencies=[Depends(operator)],
    status_code=201,
    response_model=EnvironmentOut,
)
def environment(project_id: UUID, payload: EnvironmentInput) -> dict:
    from contractlab.adapters.transport import FORBIDDEN_HEADERS

    check_environment(payload.base_url)
    if payload.auth_header.lower() in FORBIDDEN_HEADERS:
        raise InputError("unsafe_header")
    with transaction() as db:
        get_project(db, project_id, mutable=True)
        row = EnvironmentRevision(project_id=project_id, **payload.model_dump())
        db.add(row)
        db.flush()
        return {"id": row.id, **payload.model_dump(), "created_at": row.created_at}


@router.get("/projects/{project_id}/environments", response_model=list[EnvironmentOut])
def environments(project_id: UUID) -> list[dict]:
    with transaction() as db:
        get_project(db, project_id)
        return [
            {
                "id": row.id,
                "label": row.label,
                "base_url": row.base_url,
                "auth_mode": row.auth_mode,
                "auth_header": row.auth_header,
                "created_at": row.created_at,
            }
            for row in db.scalars(
                select(EnvironmentRevision)
                .where(EnvironmentRevision.project_id == project_id)
                .order_by(EnvironmentRevision.created_at.desc())
                .limit(100)
            )
        ]


class CredentialInput(DTO):
    environment_id: UUID
    actor: str = Field(pattern=r"^[A-Za-z0-9_-]{1,50}$")
    value: SecretStr = Field(min_length=1, max_length=8192)


def credential_dto(row: CredentialRevision) -> dict:
    return {
        "id": row.id,
        "environment_id": row.environment_id,
        "actor": row.actor,
        "present": True,
        "revoked_at": row.revoked_at,
        "created_at": row.created_at,
    }


@router.post(
    "/projects/{project_id}/credentials",
    dependencies=[Depends(operator)],
    status_code=201,
    response_model=CredentialOut,
)
def credential(project_id: UUID, payload: CredentialInput) -> dict:
    value = payload.value.get_secret_value()
    if any(ord(c) < 32 or ord(c) > 126 for c in value):
        raise InputError("credential_format")
    with transaction() as db:
        get_project(db, project_id, mutable=True)
        scoped(db, EnvironmentRevision, payload.environment_id, project_id)
        row = CredentialRevision(
            project_id=project_id,
            environment_id=payload.environment_id,
            actor=payload.actor,
            ciphertext=encrypt(value),
        )
        db.add(row)
        db.flush()
        return credential_dto(row)


@router.get("/projects/{project_id}/credentials", response_model=list[CredentialOut])
def credentials(project_id: UUID) -> list[dict]:
    with transaction() as db:
        get_project(db, project_id)
        return [
            credential_dto(row)
            for row in db.scalars(
                select(CredentialRevision)
                .where(CredentialRevision.project_id == project_id)
                .order_by(CredentialRevision.created_at.desc())
                .limit(100)
            )
        ]


@router.post(
    "/projects/{project_id}/credentials/{revision_id}/revoke",
    dependencies=[Depends(operator)],
    response_model=CredentialOut,
)
def revoke_credential(project_id: UUID, revision_id: UUID) -> dict:
    with transaction() as db:
        row = scoped(db, CredentialRevision, revision_id, project_id)
        row.revoked_at = row.revoked_at or now()
        return credential_dto(row)


@router.post("/projects/{project_id}/preflight")
def preview(project_id: UUID, payload: Configuration) -> dict:
    with transaction() as db:
        return preflight(db, project_id, payload)


@router.post(
    "/projects/{project_id}/configurations",
    dependencies=[Depends(operator)],
    status_code=201,
    response_model=ConfigurationOut,
)
def configuration(project_id: UUID, payload: Configuration) -> dict:
    with transaction() as db:
        preflight(db, project_id, payload)
        snapshot = payload.model_dump(mode="json")
        row = ConfigurationRevision(
            project_id=project_id, payload=snapshot, digest=digest(snapshot)
        )
        db.add(row)
        db.flush()
        return {
            "id": row.id,
            "payload": row.payload,
            "hash": row.digest,
            "created_at": row.created_at,
        }


@router.get("/projects/{project_id}/configurations", response_model=list[ConfigurationOut])
def configurations(project_id: UUID) -> list[dict]:
    with transaction() as db:
        get_project(db, project_id)
        return [
            {"id": row.id, "payload": row.payload, "hash": row.digest, "created_at": row.created_at}
            for row in db.scalars(
                select(ConfigurationRevision)
                .where(ConfigurationRevision.project_id == project_id)
                .order_by(ConfigurationRevision.created_at.desc())
                .limit(100)
            )
        ]


class RunInput(DTO):
    configuration_id: UUID


@router.post("/projects/{project_id}/runs", status_code=202, response_model=RunOut)
def create_run(
    project_id: UUID,
    payload: RunInput,
    response: Response,
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    run, _ = submit(project_id, payload.configuration_id, idempotency_key)
    submission_headers(response, project_id, idempotency_key, run.id)
    return run_dto(run)


def submission_headers(response: Response, project_id: UUID, key: str, run_id: UUID) -> None:
    with transaction() as db:
        record = db.get(IdempotencyRecord, (project_id, key))
        if record is not None:
            response.headers["Idempotency-Expires-At"] = record.expires_at.isoformat()
    response.headers["Location"] = "/api/v1/runs/" + str(run_id)


@router.get("/projects/{project_id}/runs", response_model=Page[RunOut])
def runs(
    project_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    status: str | None = None,
    gate: str | None = None,
) -> dict:
    with transaction() as db:
        get_project(db, project_id)
        query = select(Run).where(Run.project_id == project_id)
        if status:
            query = query.where(Run.status == status)
        if gate:
            query = query.where(Run.gate == gate)
        return {
            "items": [
                run_dto(r)
                for r in db.scalars(
                    query.order_by(Run.created_at.desc()).offset(offset).limit(limit)
                )
            ],
            "total": db.scalar(select(func.count()).select_from(query.subquery())),
        }


@router.get("/runs/{run_id}", response_model=RunOut)
def run_detail(run_id: UUID) -> dict:
    with transaction() as db:
        row = db.get(Run, run_id)
        if row is None:
            raise ApiError(404, "not_found", "Прогон не найден")
        return run_dto(row)


@router.get("/runs/{run_id}/cases")
def cases(
    run_id: UUID, offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100)
) -> dict:
    with transaction() as db:
        if db.get(Run, run_id) is None:
            raise ApiError(404, "not_found", "Прогон не найден")
        rows = list(
            db.scalars(
                select(TestCase)
                .where(TestCase.run_id == run_id)
                .order_by(TestCase.created_at)
                .offset(offset)
                .limit(limit)
            )
        )
        return {
            "items": [
                {
                    "id": row.id,
                    "stable_id": row.stable_id,
                    "operation": row.operation,
                    "mode": row.mode,
                    "actor": row.actor,
                    "digest": row.digest,
                    "observations": [
                        {"side": obs.side, **obs.evidence}
                        for obs in db.scalars(
                            select(Observation).where(Observation.case_id == row.id)
                        )
                    ],
                }
                for row in rows
            ]
        }


@router.get("/runs/{run_id}/findings")
def findings(
    run_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    category: str | None = None,
) -> dict:
    with transaction() as db:
        run = db.get(Run, run_id)
        if run is None:
            raise ApiError(404, "not_found", "Прогон не найден")
        all_findings = (
            run.report["findings"]
            if run.report
            else [
                row.payload
                for row in db.scalars(select(FindingRecord).where(FindingRecord.run_id == run_id))
            ]
        )
        filtered = [f for f in all_findings if category is None or f["category"] == category]
        return {"items": filtered[offset : offset + limit], "total": len(filtered)}


@router.post("/runs/{run_id}/cancel", response_model=RunOut)
def cancel_run(run_id: UUID) -> dict:
    return run_dto(cancel(run_id))


class ReplayInput(DTO):
    candidate_spec: UUID | None = None
    candidate_environment: UUID | None = None
    credentials: dict[str, dict[str, UUID]] | None = None
    ignore: list[dict] | None = Field(default=None, max_length=50)
    sort: list[dict] | None = Field(default=None, max_length=20)
    exceptions: list[dict] | None = Field(default=None, max_length=50)


@router.post("/runs/{run_id}/replay", status_code=202, response_model=RunOut)
def replay(
    run_id: UUID,
    payload: ReplayInput,
    response: Response,
    user: Annotated[dict, Depends(identity)],
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    changes = payload.model_dump(mode="json", exclude_none=True)
    if user["role"] == "ci" and any(
        key in changes for key in ["ignore", "sort", "exceptions", "credentials"]
    ):
        raise ApiError(
            403, "operator_required", "CI не изменяет политики сравнения и credential refs"
        )
    with transaction() as db:
        parent = db.get(Run, run_id)
        if parent is None:
            raise ApiError(404, "not_found", "Прогон не найден")
        snapshot = {**parent.snapshot["configuration"], **changes}
        config = Configuration.model_validate(snapshot)
        old_actors = {
            side: set(actors)
            for side, actors in parent.snapshot["configuration"].get("credentials", {}).items()
        }
        if {side: set(actors) for side, actors in config.credentials.items()} != old_actors:
            raise InputError("replay_actor_change", message="Replay не меняет actor slots")
        preflight(db, parent.project_id, config)
        content_hash = digest(config.model_dump(mode="json"))
        revision = db.scalar(
            select(ConfigurationRevision).where(
                ConfigurationRevision.project_id == parent.project_id,
                ConfigurationRevision.digest == content_hash,
            )
        )
        if revision is None:
            revision = ConfigurationRevision(
                project_id=parent.project_id,
                payload=config.model_dump(mode="json"),
                digest=content_hash,
            )
            db.add(revision)
            db.flush()
        project_id, config_id = parent.project_id, revision.id
    result, _ = submit(
        project_id, config_id, idempotency_key, parent=run_id, replay_changes=changes
    )
    submission_headers(response, project_id, idempotency_key, result.id)
    return run_dto(result)


@router.get("/runs/{run_id}/export")
def export(run_id: UUID, format: str = Query(default="json", pattern=r"^(json|html)$")) -> Response:
    from contractlab.adapters.reports import render_html

    row = run_detail(run_id)
    if row["report"] is None:
        raise ApiError(409, "report_pending", "Отчёт ещё не готов")
    headers = {
        "Content-Disposition": f'attachment; filename="contractlab-{run_id}.{format}"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    }
    if format == "json":
        return JSONResponse(row["report"], headers=headers)
    headers["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
    )
    return HTMLResponse(render_html(row["report"]), headers=headers)


@router.post("/demo-project", dependencies=[Depends(operator)], status_code=201)
def demo_project() -> dict:
    if settings().mode not in {"demo", "test"}:
        raise ApiError(404, "not_found", "Недоступно")
    from contractlab.application.admin import create_demo_project

    return create_demo_project()
