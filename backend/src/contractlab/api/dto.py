"""Public response models. Private ORM columns cannot accidentally become API fields."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from contractlab.domain.configuration import Configuration


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page[T](Output):
    items: list[T]
    total: int


class CoverageOut(Output):
    selected: int
    executed: int
    skipped: int
    errors: int


class FindingOut(Output):
    category: str
    rule_id: str
    operation: str
    pointer: str
    severity: str
    message: str
    side: str
    case_id: str | None = None
    accepted_reason: str | None = None
    expected: str | int | None = None
    observed: str | int | None = None
    fingerprint: str


class ReportOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    schema_version: Literal[1] = 1
    mode: Literal["contract-only", "release-check"]
    status: Literal[
        "queued", "preparing", "running", "completed", "cancelled", "failed", "interrupted"
    ]
    gate: Literal["pass", "regression", "incomplete", "cancelled"]
    coverage: CoverageOut
    findings: list[FindingOut]
    behavior: str = "not_checked"
    access: str = "not_checked"


class RunOut(Output):
    id: UUID
    project_id: UUID
    config_id: UUID
    status: str
    gate: str
    coverage: CoverageOut
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    parent_run_id: UUID | None
    manifest_digest: str | None
    snapshot: dict[str, Any]
    report: ReportOut | None
    cancel_requested: bool
    mode: Literal["release-check"]


class ProjectOut(Output):
    id: UUID
    name: str
    created_at: datetime
    archived_at: datetime | None
    latest_run: RunOut | None = None


class SpecOut(Output):
    id: UUID
    label: str
    hash: str
    support: dict[str, list[str]]
    created_at: datetime


class EnvironmentOut(Output):
    id: UUID
    label: str
    base_url: str
    auth_mode: Literal["none", "bearer", "api-key"]
    auth_header: str
    created_at: datetime


class CredentialOut(Output):
    id: UUID
    environment_id: UUID
    actor: str
    present: bool
    revoked_at: datetime | None
    created_at: datetime


class ConfigurationOut(Output):
    id: UUID
    payload: Configuration
    hash: str
    created_at: datetime
