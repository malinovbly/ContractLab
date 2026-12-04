"""Local-only administrator actions. Never expose bootstrap, reset, or network policy over HTTP."""

import json
import secrets
import sys
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import select, text

from contractlab.adapters.crypto import encrypt, token_hash
from contractlab.adapters.database import transaction
from contractlab.adapters.models import (
    ApiToken,
    ConfigurationRevision,
    CredentialRevision,
    EnvironmentRevision,
    Operator,
    Project,
    Run,
    SpecRevision,
    now,
)
from contractlab.api.auth import hasher
from contractlab.application.configuration import preflight
from contractlab.application.runs import ACTIVE
from contractlab.domain.configuration import Configuration
from contractlab.domain.openapi import digest, import_spec
from contractlab.settings import settings

ROOT = Path(__file__).resolve().parents[4]


def bootstrap() -> None:
    with transaction() as db:
        if db.scalar(select(Operator.id).limit(1)) is None:
            db.add(
                Operator(
                    login=settings().operator_login,
                    password_hash=hasher.hash(settings().secret("operator-password")),
                )
            )
    print("Operator bootstrapped; password remains in installation secret file")


def create_demo_project() -> dict:
    cfg = settings()
    if cfg.mode not in {"demo", "test"}:
        raise ValueError("Demo is forbidden")
    with transaction() as db:
        project = Project(name="Orders API · демо")
        db.add(project)
        db.flush()
        row: SpecRevision | EnvironmentRevision | ConfigurationRevision
        specs: dict[str, UUID] = {}
        for name in ["baseline", "candidate-broken", "candidate-fixed"]:
            parsed = import_spec((ROOT / "demo/specs" / (name + ".json")).read_bytes())
            row = SpecRevision(
                project_id=project.id,
                label=parsed["document"]["info"]["version"],
                digest=parsed["hash"],
                document=parsed["document"],
                support=parsed["support"],
            )
            db.add(row)
            db.flush()
            specs[name] = row.id
        environments: dict[str, UUID] = {}
        credentials: dict[str, dict[str, UUID]] = {}
        for side in ["baseline", "candidate"]:
            row = EnvironmentRevision(
                project_id=project.id,
                label=side,
                base_url=f"http://127.0.0.1:{cfg.ports[side]}",
                auth_mode="bearer",
                auth_header="Authorization",
            )
            db.add(row)
            db.flush()
            environments[side] = row.id
            credentials[side] = {}
            for actor in ["alice", "bob", "admin"]:
                credential = CredentialRevision(
                    project_id=project.id,
                    environment_id=row.id,
                    actor=actor,
                    ciphertext=encrypt(cfg.secret("demo-" + actor)),
                )
                db.add(credential)
                db.flush()
                credentials[side][actor] = credential.id
        ignore = []
        for path in ["/orders", "/orders/{id}"]:
            for key in ["id", "updated_at", "request_id"]:
                ignore.append(
                    {
                        "operation": "GET " + path,
                        "pointer": ("/items/0" if path == "/orders" else "") + "/" + key,
                        "reason": "Явные физические IDs и динамические поля синтетического стенда",
                    }
                )
        configurations = {}
        for version in ["broken", "fixed"]:
            payload = Configuration.model_validate(
                {
                    "label": "Demo " + version,
                    "baseline_spec": specs["baseline"],
                    "candidate_spec": specs["candidate-" + version],
                    "baseline_environment": environments["baseline"],
                    "candidate_environment": environments["candidate"],
                    "credentials": credentials,
                    "fixtures": {
                        "order-owned-by-alice": {"baseline": "b-100", "candidate": "c-900"}
                    },
                    "operations": [
                        {"path": "/health", "positive": 1, "negative": 0},
                        {"path": "/orders", "positive": 2, "negative": 1},
                        {
                            "path": "/orders/{id}",
                            "path_parameters": {"id": "$fixture:order-owned-by-alice"},
                            "positive": 1,
                            "negative": 0,
                        },
                    ],
                    "manual_cases": [
                        {
                            "path": "/orders/{id}",
                            "actor": actor,
                            "path_parameters": {"id": "$fixture:order-owned-by-alice"},
                            "expected_status": 403 if actor == "bob" else 200,
                            "access": True,
                            **(
                                {"owner_pointer": "/owner", "owner_value": "alice"}
                                if actor != "bob"
                                else {}
                            ),
                        }
                        for actor in ["alice", "bob", "admin"]
                    ],
                    "ignore": ignore,
                }
            )
            preflight(db, project.id, payload)
            row = ConfigurationRevision(
                project_id=project.id,
                payload=payload.model_dump(mode="json"),
                digest=digest(payload.model_dump(mode="json")),
            )
            db.add(row)
            db.flush()
            configurations[version] = str(row.id)
        return {
            "id": str(project.id),
            "name": project.name,
            "configurations": configurations,
            "specs": {k: str(v) for k, v in specs.items()},
        }


def retention() -> dict:
    cfg = settings()
    removed = 0
    revisions_removed = 0
    with transaction() as db:
        for project_id in db.scalars(select(Project.id)):
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:project,452004))"),
                {"project": str(project_id)},
            )
            terminal = list(
                db.scalars(
                    select(Run)
                    .where(Run.project_id == project_id, ~Run.status.in_(ACTIVE))
                    .order_by(Run.created_at.desc())
                    .with_for_update(skip_locked=True)
                )
            )
            for index, run in enumerate(terminal):
                if index >= cfg.retention_runs or run.created_at < now() - timedelta(
                    days=cfg.retention_days
                ):
                    db.delete(run)
                    removed += 1
            protected_specs: set[UUID] = set()
            protected_environments: set[UUID] = set()
            protected_credentials: set[UUID] = set()
            for configuration in db.scalars(
                select(ConfigurationRevision).where(ConfigurationRevision.project_id == project_id)
            ):
                payload = configuration.payload
                protected_specs.update(
                    UUID(payload[side + "_spec"]) for side in ["baseline", "candidate"]
                )
                protected_environments.update(
                    UUID(payload[side + "_environment"]) for side in ["baseline", "candidate"]
                )
                protected_credentials.update(
                    UUID(value)
                    for actors in payload.get("credentials", {}).values()
                    for value in actors.values()
                )
            cutoff = now() - timedelta(days=cfg.retention_days)
            for credential in db.scalars(
                select(CredentialRevision).where(CredentialRevision.project_id == project_id)
            ):
                if credential.id not in protected_credentials and credential.created_at < cutoff:
                    db.delete(credential)
                    revisions_removed += 1
                else:
                    protected_environments.add(credential.environment_id)
            db.flush()
            for spec in db.scalars(
                select(SpecRevision).where(
                    SpecRevision.project_id == project_id, SpecRevision.created_at < cutoff
                )
            ):
                if spec.id not in protected_specs:
                    db.delete(spec)
                    revisions_removed += 1
            for environment in db.scalars(
                select(EnvironmentRevision).where(
                    EnvironmentRevision.project_id == project_id,
                    EnvironmentRevision.created_at < cutoff,
                )
            ):
                if environment.id not in protected_environments:
                    db.delete(environment)
                    revisions_removed += 1
    return {"removed": removed, "unused_revisions_removed": revisions_removed}


def ci_token() -> None:
    value = secrets.token_urlsafe(32)
    with transaction() as db:
        db.add(
            ApiToken(
                label="Local demo CLI",
                token_hash=token_hash(value),
                expires_at=now() + timedelta(days=30),
            )
        )
    directory = settings().directory
    (directory / "cli-token").write_text(value, encoding="utf-8")
    (directory / "cli.json").write_text(
        json.dumps({"server_url": settings().origin, "token_file": str(directory / "cli-token")}),
        encoding="utf-8",
    )
    print("CLI token saved in private installation file; value not printed")


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "bootstrap":
        bootstrap()
    elif command == "demo-seed":
        print(json.dumps(create_demo_project()))
    elif command == "demo-reset":
        print("Synthetic fixture data is immutable; mode reset; IDs preserved")
    elif command == "ci-token":
        ci_token()
    elif command == "retention":
        print(json.dumps(retention()))
    else:
        raise SystemExit("Administrator command is not implemented: " + command)
