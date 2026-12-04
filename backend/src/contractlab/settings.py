"""Installation configuration is private and never returned by HTTP."""

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    installation_id: str
    mode: Literal["demo", "test", "production"]
    ports: dict[str, int]
    directory: Path
    db_name: str
    db_user: str
    operator_login: str
    origin: str
    allowlist: list[dict]
    retention_days: int = Field(default=30, ge=1, le=365)
    retention_runs: int = Field(default=100, ge=1, le=1000)

    @model_validator(mode="after")
    def safe_mode(self) -> Self:
        if len(set(self.ports.values())) != len(self.ports):
            raise ValueError("Ports must be distinct")
        if self.mode == "production":
            # External production deployment remains blocked until ACL/TLS/egress validation.
            raise ValueError("Production profile requires E13 native security gates")
        return self

    def secret(self, name: str) -> str:
        if name not in {
            "master-key",
            "db-password",
            "operator-password",
            "demo-alice",
            "demo-bob",
            "demo-admin",
        }:
            raise ValueError("Unknown secret file")
        return (self.directory / name).read_text(encoding="utf-8").strip()


@lru_cache
def settings() -> Settings:
    path = Path(os.environ["CONTRACTLAB_CONFIG"])
    return Settings.model_validate(json.loads(path.read_text(encoding="utf-8")))
