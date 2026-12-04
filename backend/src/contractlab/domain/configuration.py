"""Declarative configuration; no executable expressions, URLs, or arbitrary methods."""

import re
from datetime import datetime
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class DTO(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=2048, allow_inf_nan=False)


class Operation(DTO):
    method: Literal["GET"] = "GET"
    path: str = Field(min_length=1, max_length=500, pattern=r"^/[^?#\\]*$")
    actor: str = Field(default="alice", pattern=r"^[a-zA-Z0-9_-]{1,50}$")
    path_parameters: dict[str, str | int] = Field(default_factory=dict, max_length=20)
    positive: int = Field(default=2, ge=0, le=10)
    negative: int = Field(default=1, ge=0, le=5)


class ManualCase(DTO):
    method: Literal["GET"] = "GET"
    path: str = Field(min_length=1, max_length=500, pattern=r"^/[^?#\\]*$")
    actor: str = Field(default="alice", pattern=r"^[a-zA-Z0-9_-]{1,50}$")
    path_parameters: dict[str, str | int] = Field(default_factory=dict, max_length=20)
    query: dict[str, str | int | float | bool] = Field(default_factory=dict, max_length=30)
    expected_status: int = Field(ge=100, le=599)
    owner_pointer: str | None = None
    owner_value: str | None = Field(default=None, max_length=100)
    access: bool = False


def validate_pointer(value: str) -> str:
    if (
        not value.startswith("/")
        or re.search(r"~(?![01])", value)
        or "*" in value
        or len(value) > 500
    ):
        raise ValueError("Требуется точный JSON Pointer; root/wildcard запрещены")
    return value


class IgnoreRule(DTO):
    operation: str
    pointer: str
    reason: str = Field(min_length=3, max_length=300)
    _pointer = field_validator("pointer")(validate_pointer)


class SortRule(DTO):
    operation: str
    pointer: str
    key: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=3, max_length=300)
    _pointer = field_validator("pointer")(validate_pointer)


class ExceptionRule(DTO):
    operation: str
    pointer: str
    rule_id: Literal["D01", "D02", "D03", "D04", "D05", "D06", "D07", "D08", "value_difference"]
    reason: str = Field(min_length=3, max_length=300)
    author: str = Field(min_length=1, max_length=100)
    expires_at: datetime
    _pointer = field_validator("pointer")(validate_pointer)

    @field_validator("expires_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Timezone is required")
        return value


class Configuration(DTO):
    schema_version: Literal[1] = 1
    label: str = Field(default="Проверка релиза", min_length=1, max_length=100)
    baseline_spec: UUID
    candidate_spec: UUID
    baseline_environment: UUID
    candidate_environment: UUID
    credentials: dict[str, dict[str, UUID]] = Field(default_factory=dict)
    operations: list[Operation] = Field(min_length=1, max_length=20)
    manual_cases: list[ManualCase] = Field(default_factory=list, max_length=20)
    fixtures: dict[str, dict[Literal["baseline", "candidate"], str | int]] = Field(
        default_factory=dict, max_length=100
    )
    ignore: list[IgnoreRule] = Field(default_factory=list, max_length=50)
    sort: list[SortRule] = Field(default_factory=list, max_length=20)
    exceptions: list[ExceptionRule] = Field(default_factory=list, max_length=50)
    seed: int = Field(default=42, ge=0, le=2147483647)
    max_cases: int = Field(default=320, ge=1, le=320)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        selected = {"GET " + x.path for x in self.operations}
        if len(selected) != len(self.operations):
            raise ValueError("Operations must be unique")
        if (
            sum(o.positive + o.negative for o in self.operations) + len(self.manual_cases)
            > self.max_cases
        ):
            raise ValueError("Case budget exceeded")
        for manual in self.manual_cases:
            if "GET " + manual.path not in selected:
                raise ValueError("Manual case must belong to selected operation")
            if manual.owner_pointer:
                validate_pointer(manual.owner_pointer)
        if set(self.credentials) - {"baseline", "candidate"}:
            raise ValueError("Unknown credential side")
        rules: list[IgnoreRule | SortRule | ExceptionRule] = [
            *self.ignore,
            *self.sort,
            *self.exceptions,
        ]
        for rule in rules:
            if rule.operation not in selected:
                raise ValueError("Rule must refer to selected operation")
        return self


def mapped(value: Any, fixtures: dict, side: str) -> Any:
    if isinstance(value, str) and value.startswith("$fixture:"):
        name = value.split(":", 1)[1]
        if name not in fixtures or side not in fixtures[name]:
            from contractlab.domain.openapi import InputError

            raise InputError(
                "missing_fixture", message="Не настроено соответствие логической фикстуры"
            )
        return fixtures[name][side]
    return value
