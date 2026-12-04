"""Durable queue, idempotent submit, and fencing for every worker write."""

from dataclasses import asdict
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from contractlab.adapters.crypto import encrypt
from contractlab.adapters.database import transaction
from contractlab.adapters.models import (
    ConfigurationRevision,
    FindingRecord,
    IdempotencyRecord,
    Observation,
    Run,
    RunAttempt,
    TestCase,
    now,
)
from contractlab.api.auth import ApiError
from contractlab.application.configuration import get_project, preflight, scoped
from contractlab.domain.configuration import Configuration
from contractlab.domain.models import Coverage, Finding, Report
from contractlab.domain.openapi import digest

ACTIVE = {"queued", "preparing", "running"}


class LostLease(RuntimeError):
    pass


def submit(
    project_id: UUID,
    config_id: UUID,
    key: str,
    *,
    parent: UUID | None = None,
    replay_changes: dict | None = None,
) -> tuple[Run, bool]:
    if not 8 <= len(key) <= 100 or not key.isascii():
        raise ApiError(
            422, "idempotency_key", "Idempotency-Key должен содержать 8–100 ASCII символов"
        )
    payload_digest = digest(
        {
            "configuration_id": str(config_id),
            "parent_run_id": str(parent) if parent else None,
            "changes": replay_changes,
        }
    )
    with transaction() as db:
        db.execute(text("select pg_advisory_xact_lock(452001)"))
        project = get_project(db, project_id)
        prior = db.get(IdempotencyRecord, (project_id, key))
        if prior and prior.expires_at > now():
            if prior.payload_digest != payload_digest:
                raise ApiError(
                    409, "idempotency_conflict", "Ключ уже использован с другим snapshot"
                )
            result = db.get(Run, prior.run_id)
            if result is None:
                raise ApiError(
                    410, "idempotency_result_expired", "Результат удалён политикой хранения"
                )
            return result, False
        if prior:
            db.delete(prior)
            db.flush()
        if project.archived_at:
            raise ApiError(409, "project_archived", "Проект архивирован")
        revision = scoped(db, ConfigurationRevision, config_id, project_id)
        config = Configuration.model_validate(revision.payload)
        preflight(db, project_id, config)
        if (
            db.scalar(select(func.count()).select_from(Run).where(Run.status.in_(ACTIVE))) or 0
        ) >= 20:
            raise ApiError(429, "queue_full", "Достигнут лимит 20 ожидающих/активных прогонов")
        parent_run = None
        if parent:
            parent_run = scoped(db, Run, parent, project_id)
            if parent_run.status in ACTIVE or not parent_run.manifest:
                raise ApiError(
                    409, "replay_unavailable", "Исходный прогон не имеет завершённого manifest"
                )
        snapshot = {
            "configuration": revision.payload,
            "configuration_hash": revision.digest,
            "mode": "release-check",
            "replay_changes": replay_changes or {},
            "parent_manifest_hash": parent_run.manifest_digest if parent_run else None,
        }
        run = Run(
            project_id=project_id,
            config_id=config_id,
            seed=config.seed,
            snapshot=snapshot,
            parent_run_id=parent,
            manifest=parent_run.manifest if parent_run else None,
            manifest_digest=parent_run.manifest_digest if parent_run else None,
            coverage={"selected": 0, "executed": 0, "skipped": 0, "errors": 0},
        )
        db.add(run)
        db.flush()
        db.add(
            IdempotencyRecord(
                project_id=project_id,
                key=key,
                payload_digest=payload_digest,
                run_id=run.id,
                expires_at=now() + timedelta(hours=24),
            )
        )
        return run, True


def claim(worker_id: str) -> tuple[UUID, UUID] | None:
    with transaction() as db:
        db.execute(text("select pg_advisory_xact_lock(452002)"))
        if db.scalar(select(Run.id).where(Run.status.in_(["preparing", "running"])).limit(1)):
            return None  # One active run per installation, even if two workers start.
        run = db.scalar(
            select(Run)
            .where(Run.status == "queued", Run.cancel_requested.is_(False))
            .order_by(Run.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if run is None:
            return None
        attempt = RunAttempt(
            run_id=run.id, worker_id=worker_id, lease_until=now() + timedelta(seconds=30)
        )
        db.add(attempt)
        run.status, run.started_at = "preparing", now()
        db.flush()
        return run.id, attempt.token


def fenced(db: Session, run_id: UUID, token: UUID) -> Run:
    run = db.get(Run, run_id, with_for_update=True)
    attempt = db.scalar(select(RunAttempt).where(RunAttempt.run_id == run_id))
    if (
        run is None
        or run.status not in {"preparing", "running"}
        or attempt is None
        or attempt.token != token
        or attempt.lease_until <= now()
    ):
        raise LostLease("Attempt is stale or terminal")
    return run


def heartbeat(run_id: UUID, token: UUID) -> bool:
    with transaction() as db:
        run = fenced(db, run_id, token)
        if run.cancel_requested:
            return False
        attempt = db.scalar(select(RunAttempt).where(RunAttempt.run_id == run_id))
        if attempt is None:
            raise LostLease("Attempt disappeared")
        attempt.heartbeat, attempt.lease_until = now(), now() + timedelta(seconds=30)
        return True


def save_manifest(run_id: UUID, token: UUID, manifest: dict) -> dict[str, UUID]:
    with transaction() as db:
        run = fenced(db, run_id, token)
        if run.cancel_requested:
            raise LostLease("Cancelled")
        run.manifest, run.manifest_digest = encrypt(manifest), digest(manifest)
        run.coverage = {
            "selected": len(manifest["cases"]),
            "executed": 0,
            "skipped": 0,
            "errors": 0,
        }
        run.status = "running"
        ids = {}
        for case in manifest["cases"]:
            row = TestCase(
                run_id=run_id,
                stable_id=case["id"],
                operation="GET " + case["path"],
                mode=case["mode"],
                actor=case["actor"],
                ciphertext=encrypt(case),
                digest=digest(case),
            )
            db.add(row)
            db.flush()
            ids[case["id"]] = row.id
        return ids


def save_pair(
    run_id: UUID, token: UUID, case_id: UUID, evidence: dict, findings: list, coverage: Coverage
) -> None:
    with transaction() as db:
        run = fenced(db, run_id, token)
        if run.cancel_requested:
            raise LostLease("Cancelled")
        case = db.get(TestCase, case_id)
        if case is None or case.run_id != run_id:
            raise LostLease("Case belongs to another run")
        for side, value in evidence.items():
            db.add(Observation(case_id=case_id, side=side, attempt_token=token, evidence=value))
        for finding in findings:
            db.add(FindingRecord(run_id=run_id, case_id=case_id, payload=asdict(finding)))
        run.coverage = asdict(coverage)


def finalize(run_id: UUID, token: UUID, report: dict, status: str = "completed") -> None:
    with transaction() as db:
        run = fenced(db, run_id, token)
        if run.cancel_requested:
            status, report = "cancelled", {**report, "gate": "cancelled", "status": "cancelled"}
        run.status, run.gate, run.report, run.finished_at = status, report["gate"], report, now()
        run.coverage = report["coverage"]


def cancel(run_id: UUID) -> Run:
    with transaction() as db:
        run = db.get(Run, run_id, with_for_update=True)
        if run is None:
            raise ApiError(404, "not_found", "Прогон не найден")
        if run.status in ACTIVE:
            run.cancel_requested = True
            if run.status == "queued":
                report = Report(
                    mode="release-check",
                    status="cancelled",
                    gate="cancelled",
                    coverage=Coverage(**run.coverage),
                ).to_dict()
                run.status, run.gate, run.report, run.finished_at = (
                    "cancelled",
                    "cancelled",
                    report,
                    now(),
                )
        return run


def reconcile() -> None:
    with transaction() as db:
        stale = list(
            db.scalars(
                select(Run)
                .outerjoin(RunAttempt, RunAttempt.run_id == Run.id)
                .where(
                    ((Run.status == "queued") & (Run.created_at < now() - timedelta(minutes=10)))
                    | (Run.status.in_(["preparing", "running"]) & (RunAttempt.lease_until <= now()))
                )
                .with_for_update(of=Run, skip_locked=True)
            )
        )
        for run in stale:
            reason = "queue_expired" if run.status == "queued" else "worker_lease_expired"
            coverage = Coverage(**run.coverage)
            coverage.errors += 1
            report = Report(
                mode="release-check",
                status="interrupted",
                gate="incomplete",
                coverage=coverage,
                findings=[
                    Finding(**record.payload)
                    for record in db.scalars(
                        select(FindingRecord).where(FindingRecord.run_id == run.id)
                    )
                ],
            ).to_dict()
            report["stop_reason"] = reason
            run.status, run.gate, run.report, run.finished_at = (
                "interrupted",
                "incomplete",
                report,
                now(),
            )
        db.execute(delete(IdempotencyRecord).where(IdempotencyRecord.expires_at <= now()))
