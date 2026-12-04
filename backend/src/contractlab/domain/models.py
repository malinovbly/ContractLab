"""Versioned public evidence DTOs. Never include arbitrary response values."""

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Gate = Literal["pass", "regression", "incomplete", "cancelled"]


@dataclass(frozen=True)
class Finding:
    category: str
    rule_id: str
    operation: str
    pointer: str
    severity: str
    message: str
    side: str = "candidate"
    case_id: str | None = None
    accepted_reason: str | None = None
    expected: str | int | None = None
    observed: str | int | None = None
    fingerprint: str = ""

    def __post_init__(self) -> None:
        if not self.fingerprint:
            stable = json.dumps(
                [
                    self.category,
                    self.rule_id,
                    self.operation,
                    self.pointer,
                    self.side,
                    self.case_id,
                ],
                separators=(",", ":"),
            )
            object.__setattr__(self, "fingerprint", hashlib.sha256(stable.encode()).hexdigest())
        if self.expected is None:
            object.__setattr__(self, "expected", "contract_and_explicit_assertions")
        if self.observed is None:
            object.__setattr__(self, "observed", self.rule_id)


@dataclass
class Coverage:
    selected: int = 0
    executed: int = 0
    skipped: int = 0
    errors: int = 0


@dataclass
class Report:
    mode: str
    status: str = "completed"
    gate: Gate = "incomplete"
    coverage: Coverage = field(default_factory=Coverage)
    findings: list[Finding] = field(default_factory=list)
    schema_version: int = 1
    behavior: str = "not_checked"
    access: str = "not_checked"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def release_gate(
    *, cancelled: bool, coverage: Coverage, findings: list[Finding], baseline_defect: bool = False
) -> Gate:
    if cancelled:
        return "cancelled"
    if (
        baseline_defect
        or coverage.selected == 0
        or coverage.errors
        or coverage.skipped
        or coverage.executed != coverage.selected
    ):
        return "incomplete"
    if any(
        f.severity in {"breaking", "needs_review", "error"} and not f.accepted_reason
        for f in findings
    ):
        return "regression"
    return "pass"
