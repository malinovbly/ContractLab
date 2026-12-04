"""Encrypted native PostgreSQL backup and guarded restore into an empty installation."""

import argparse
import hashlib
import json
import os
import subprocess
import uuid
from pathlib import Path

from cryptography.fernet import Fernet
from sqlalchemy import text

from contractlab.adapters.database import engine
from contractlab.adapters.private_files import secure_directory
from contractlab.settings import settings

ROOT = Path(__file__).resolve().parents[4]
PG = Path(os.environ.get("CONTRACTLAB_PG_BIN", str(ROOT / ".local/postgresql/pgsql/bin")))


def pg_binary(name: str) -> Path:
    return PG / (name + (".exe" if os.name == "nt" else ""))


def pg_environment() -> dict[str, str]:
    cfg = settings()
    passfile = cfg.directory / "pgpass"
    passfile.write_text(
        f"127.0.0.1:{cfg.ports['db']}:*:{cfg.db_user}:{cfg.secret('db-password')}\n",
        encoding="utf-8",
    )
    if os.name != "nt":
        passfile.chmod(0o600)
    env = os.environ.copy()
    env["PGPASSFILE"] = str(passfile)
    return env


def connection_args() -> list[str]:
    cfg = settings()
    return [
        "--host",
        "127.0.0.1",
        "--port",
        str(cfg.ports["db"]),
        "--username",
        cfg.db_user,
        "--dbname",
        cfg.db_name,
        "--no-password",
    ]


def backup(output: Path, key_output: Path) -> dict:
    cfg = settings()
    for path in [output, key_output]:
        if not path.resolve().is_relative_to((ROOT / ".local").resolve()):
            raise ValueError(
                "Use a private project .local backup/key directory in this local profile"
            )
    if output.resolve() == key_output.resolve():
        raise ValueError("Backup and recovery key must be separate files")
    if output.exists() or key_output.exists():
        raise ValueError("Existing backups/keys are never overwritten")
    secure_directory(output.parent)
    secure_directory(key_output.parent)
    with engine().connect() as connection:
        if connection.execute(
            text("SELECT count(*) FROM runs WHERE status IN ('queued','preparing','running')")
        ).scalar_one():
            raise ValueError("Drain/cancel active runs before a consistent release backup")
    raw = cfg.directory / ("backup-" + uuid.uuid4().hex + ".raw")
    try:
        subprocess.run(
            [
                str(pg_binary("pg_dump")),
                *connection_args(),
                "--format=custom",
                "--no-owner",
                "--no-acl",
                "--file",
                str(raw),
            ],
            env=pg_environment(),
            check=True,
            capture_output=True,
        )
        if raw.stat().st_size > 256 * 1024 * 1024:
            raise ValueError("Backup exceeds the bounded 256 MiB profile")
        payload = Fernet(cfg.secret("master-key").encode()).encrypt(raw.read_bytes())
        output.write_bytes(payload)
        keys = {
            name: cfg.secret(name)
            for name in ["master-key", "operator-password", "demo-alice", "demo-bob", "demo-admin"]
        }
        key_output.write_text(
            json.dumps({"installation_id": cfg.installation_id, "keys": keys}), encoding="utf-8"
        )
        if os.name != "nt":
            output.chmod(0o600)
            key_output.chmod(0o600)
        result = {
            "schema_version": 1,
            "installation_id": cfg.installation_id,
            "sha256": hashlib.sha256(payload).hexdigest(),
            "bytes": len(payload),
            "postgresql": "17",
            "encrypted": True,
        }
        output.with_suffix(output.suffix + ".manifest.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
        return result
    finally:
        if raw.exists():
            raw.unlink()


def restore(source: Path, key_source: Path) -> dict:
    cfg = settings()
    if cfg.mode not in {"test", "demo"}:
        raise ValueError("Production restore requires reviewed operations profile")
    with engine().connect() as connection:
        tables = connection.execute(
            text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
        ).scalar_one()
        if tables:
            raise ValueError(
                "Restore target must be an empty installation database; existing data is preserved"
            )
    metadata = json.loads(
        source.with_suffix(source.suffix + ".manifest.json").read_text(encoding="utf-8")
    )
    payload = source.read_bytes()
    if hashlib.sha256(payload).hexdigest() != metadata["sha256"]:
        raise ValueError("Backup integrity mismatch")
    recovery = json.loads(key_source.read_text(encoding="utf-8"))
    if metadata["installation_id"] != recovery["installation_id"]:
        raise ValueError("Recovery key belongs to another backup")
    plaintext = Fernet(recovery["keys"]["master-key"].encode()).decrypt(payload)
    raw = cfg.directory / ("restore-" + uuid.uuid4().hex + ".raw")
    try:
        raw.write_bytes(plaintext)
        subprocess.run(
            [
                str(pg_binary("pg_restore")),
                *connection_args(),
                "--exit-on-error",
                "--no-owner",
                "--no-acl",
                str(raw),
            ],
            env=pg_environment(),
            check=True,
            capture_output=True,
        )
        for name, value in recovery["keys"].items():
            if name not in {
                "master-key",
                "operator-password",
                "demo-alice",
                "demo-bob",
                "demo-admin",
            }:
                raise ValueError("Unknown recovery key")
            (cfg.directory / name).write_text(value, encoding="utf-8")
        return {
            "restored": True,
            "source_installation_id": metadata["installation_id"],
            "target_installation_id": cfg.installation_id,
            "sha256": metadata["sha256"],
        }
    finally:
        if raw.exists():
            raw.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["backup", "restore"])
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--key-file", type=Path, required=True)
    args = parser.parse_args()
    result = (
        backup(args.archive, args.key_file)
        if args.command == "backup"
        else restore(args.archive, args.key_file)
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
