"""PostgreSQL durable state. JSON payloads contain only validated snapshots/evidence."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Identity:
    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Operator(Identity, Base):
    __tablename__ = "operators"
    login: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    singleton: Mapped[bool] = mapped_column(Boolean, default=True, unique=True)
    __table_args__ = (CheckConstraint("singleton = true"),)


class AuthSession(Identity, Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApiToken(Identity, Base):
    __tablename__ = "api_tokens"
    label: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginLimit(Base):
    __tablename__ = "login_limits"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(Identity, Base):
    __tablename__ = "projects"
    name: Mapped[str] = mapped_column(String(120))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectRevision(Identity):
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )


class SpecRevision(ProjectRevision, Base):
    __tablename__ = "spec_revisions"
    label: Mapped[str] = mapped_column(String(100))
    digest: Mapped[str] = mapped_column(String(64))
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)
    support: Mapped[dict[str, Any]] = mapped_column(JSONB)
    __table_args__ = (UniqueConstraint("project_id", "id"),)


class EnvironmentRevision(ProjectRevision, Base):
    __tablename__ = "environment_revisions"
    label: Mapped[str] = mapped_column(String(100))
    base_url: Mapped[str] = mapped_column(String(2048))
    auth_mode: Mapped[str] = mapped_column(String(20), default="bearer")
    auth_header: Mapped[str] = mapped_column(String(100), default="Authorization")
    __table_args__ = (
        UniqueConstraint("project_id", "id"),
        CheckConstraint("auth_mode IN ('none','bearer','api-key')"),
    )


class CredentialRevision(ProjectRevision, Base):
    __tablename__ = "credential_revisions"
    environment_id: Mapped[uuid.UUID] = mapped_column(UUID)
    actor: Mapped[str] = mapped_column(String(50))
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    key_id: Mapped[str] = mapped_column(String(30), default="v1")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("project_id", "id"),
        ForeignKeyConstraint(
            ["project_id", "environment_id"],
            ["environment_revisions.project_id", "environment_revisions.id"],
            ondelete="CASCADE",
        ),
    )


class ConfigurationRevision(ProjectRevision, Base):
    __tablename__ = "configuration_revisions"
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    digest: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("project_id", "id"),)


class Run(ProjectRevision, Base):
    __tablename__ = "runs"
    config_id: Mapped[uuid.UUID] = mapped_column(UUID)
    parent_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    gate: Mapped[str] = mapped_column(String(20), default="incomplete")
    seed: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    manifest: Mapped[bytes | None] = mapped_column(LargeBinary)
    manifest_digest: Mapped[str | None] = mapped_column(String(64))
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    coverage: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("project_id", "id"),
        ForeignKeyConstraint(
            ["project_id", "config_id"],
            ["configuration_revisions.project_id", "configuration_revisions.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "status IN ('queued','preparing','running','completed',"
            "'cancelled','failed','interrupted')"
        ),
        CheckConstraint("gate IN ('pass','regression','incomplete','cancelled')"),
        Index("ix_runs_project_created", "project_id", "created_at"),
        Index("ix_runs_status_created", "status", "created_at"),
    )


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    payload_digest: Mapped[str] = mapped_column(String(64))
    run_id: Mapped[uuid.UUID] = mapped_column(UUID)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class RunAttempt(Identity, Base):
    __tablename__ = "run_attempts"
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), unique=True
    )
    worker_id: Mapped[str] = mapped_column(String(100))
    token: Mapped[uuid.UUID] = mapped_column(UUID, default=uuid.uuid4, unique=True)
    heartbeat: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    lease_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class TestCase(Identity, Base):
    __tablename__ = "test_cases"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    stable_id: Mapped[str] = mapped_column(String(64))
    operation: Mapped[str] = mapped_column(String(500))
    mode: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str] = mapped_column(String(50))
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    digest: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("run_id", "stable_id"),)


class Observation(Identity, Base):
    __tablename__ = "observations"
    case_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("test_cases.id", ondelete="CASCADE"), index=True
    )
    side: Mapped[str] = mapped_column(String(20))
    attempt_token: Mapped[uuid.UUID] = mapped_column(UUID)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint("case_id", "side"),
        CheckConstraint("side IN ('baseline','candidate')"),
    )


class FindingRecord(Identity, Base):
    __tablename__ = "findings"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("test_cases.id", ondelete="CASCADE")
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)


class AuditEvent(Identity, Base):
    __tablename__ = "audit_events"
    actor: Mapped[str] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(100))
    resource_id: Mapped[uuid.UUID | None] = mapped_column(UUID)
    outcome: Mapped[str] = mapped_column(String(50))
