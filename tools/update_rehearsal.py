"""Rehearse compatible source update/rollback on synthetic Windows data only."""

from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4
import zipfile

import dev
import httpx


def extract(archive: Path, target: Path) -> None:
    target.mkdir(parents=True)
    with zipfile.ZipFile(archive) as bundle:
        for entry in bundle.infolist():
            if not (target / entry.filename).resolve().is_relative_to(target.resolve()):
                raise ValueError("Unsafe archive entry")
        bundle.extractall(target)


def main() -> None:
    from release import build

    previous = dev.ROOT / ".local/releases/contractlab-0.1.0-source.zip"
    if not previous.exists():
        raise SystemExit(
            "Existing previous candidate required; no fabricated release history"
        )
    previous_hash = hashlib.file_digest(previous.open("rb"), "sha256").hexdigest()
    current = build()
    directory = dev.ROOT / ".local" / ("update-" + uuid4().hex[:10])
    old_source, new_source = directory / "previous", directory / "current"
    extract(previous, old_source)
    extract(current, new_source)
    name = "contractlab-test-update-" + uuid4().hex[:8]
    dev.init(name, "test")
    cfg = dev.config(name)
    installation = dev.installation(name)
    original_env = dev.app_env
    selected = old_source

    def source_env(installation_name):
        env = original_env(installation_name)
        env["PYTHONPATH"] = str(selected / "backend/src") + os.pathsep + str(selected)
        env["CONTRACTLAB_PG_BIN"] = str(dev.PG)
        return env

    dev.app_env = source_env
    try:
        dev.up(name)
        with httpx.Client(
            base_url=cfg["origin"],
            headers={"Origin": cfg["origin"]},
            trust_env=False,
            timeout=15,
        ) as client:
            login = client.post(
                "/api/v1/auth/login",
                json={
                    "login": "operator",
                    "password": (installation / "operator-password").read_text(),
                },
            )
            login.raise_for_status()
            client.headers["X-CSRF-Token"] = login.json()["csrf"]
            project = client.post("/api/v1/demo-project").json()
            (installation / "candidate-mode").write_text("fixed")
            run = client.post(
                f"/api/v1/projects/{project['id']}/runs",
                json={"configuration_id": project["configurations"]["fixed"]},
                headers={"Idempotency-Key": str(uuid4())},
            ).json()
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                report = client.get("/api/v1/runs/" + run["id"]).json()
                if report["status"] == "completed":
                    break
                time.sleep(0.2)
            assert report["gate"] == "pass"
            report_hash = hashlib.sha256(
                json.dumps(report["report"], sort_keys=True).encode()
            ).hexdigest()
            dev.run(
                [
                    dev.PYTHON,
                    "-m",
                    "contractlab.application.operations",
                    "backup",
                    "--archive",
                    str(old_source / ".local/backups/update.enc"),
                    "--key-file",
                    str(old_source / ".local/recovery-keys/update.json"),
                ],
                env=dev.app_env(name),
            )
            update_started = time.monotonic()
            dev.down(name)
            selected = new_source
            original_run = dev.run

            def failed_migration(argv, **kwargs):
                args = [str(item) for item in argv]
                if "alembic" in args and "upgrade" in args:
                    args[-1] = "nonexistent_rehearsal_revision"
                return original_run(args, **kwargs)

            dev.run = failed_migration
            try:
                try:
                    dev.up(name)
                    raise AssertionError("Invalid revision was accepted")
                except subprocess.CalledProcessError:
                    assert not dev.probe(name)
            finally:
                dev.run = original_run
            dev.up(name)
            updated = client.get("/api/v1/runs/" + run["id"])
            updated.raise_for_status()
            assert (
                hashlib.sha256(
                    json.dumps(updated.json()["report"], sort_keys=True).encode()
                ).hexdigest()
                == report_hash
            )
            update_seconds = time.monotonic() - update_started
            rollback_started = time.monotonic()
            dev.down(name)
            selected = old_source
            dev.up(name)
            restored = client.get("/api/v1/runs/" + run["id"])
            restored.raise_for_status()
            assert (
                hashlib.sha256(
                    json.dumps(restored.json()["report"], sort_keys=True).encode()
                ).hexdigest()
                == report_hash
            )
            rollback_seconds = time.monotonic() - rollback_started
        result = {
            "date": datetime.now(UTC).isoformat(),
            "scope": "Windows synthetic local compatible schema 0001; existing locked venv",
            "previous_sha256": previous_hash,
            "current_sha256": hashlib.file_digest(
                current.open("rb"), "sha256"
            ).hexdigest(),
            "backup_before_update": True,
            "failed_migration_kept_api_closed": True,
            "updated_report_hash_unchanged": True,
            "rollback_report_hash_unchanged": True,
            "update_seconds_including_failed_migration": round(update_seconds, 3),
            "compatible_rollback_rto_seconds": round(rollback_seconds, 3),
            "compatible_rollback_lost_runs": 0,
            "incompatible_schema": "Separate encrypted backup/restore test; no incompatible product migration exists",
            "external_backup": "not_verified",
        }
        (dev.ROOT / "docs/evidence/update-rollback.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
        print(json.dumps(result))
    finally:
        dev.down(name)
        dev.app_env = original_env


if __name__ == "__main__":
    main()
