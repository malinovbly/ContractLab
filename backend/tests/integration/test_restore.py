import json
import subprocess
import sys
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import URL, create_engine, text

from contractlab.application.operations import backup
from contractlab.domain.openapi import canonical


def test_encrypted_backup_restore_empty_installation_and_safe_refusal(
    client, demo_project, native_installation
):
    import dev
    from test_release import submit, wait

    source = native_installation
    (source["directory"] / "candidate-mode").write_text("fixed")
    run = wait(client, submit(client, demo_project["id"], demo_project["configurations"]["fixed"]))
    assert run["gate"] == "pass"
    archive = source["directory"] / "backups/history.enc"
    key = source["directory"] / "recovery-keys/key.json"
    result = backup(archive, key)
    assert result["encrypted"] and not archive.read_bytes().startswith(b"PGDMP")
    name = "contractlab-test-restore-" + uuid4().hex[:8]
    dev.init(name, "test")
    target = dev.config(name)
    directory = dev.installation(name)
    try:
        dev.db_up(name)
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "contractlab.application.operations",
                "restore",
                "--archive",
                str(archive),
                "--key-file",
                str(key),
            ],
            env=dev.app_env(name),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert process.returncode == 0, process.stderr
        url = URL.create(
            "postgresql+psycopg",
            username=target["db_user"],
            password=(directory / "db-password").read_text(),
            host="127.0.0.1",
            port=target["ports"]["db"],
            database=target["db_name"],
        )
        engine = create_engine(url)
        with engine.connect() as connection:
            restored = connection.execute(
                text("SELECT report FROM runs WHERE id=:id"), {"id": run["id"]}
            ).scalar_one()
            ciphertext = connection.execute(
                text("SELECT ciphertext FROM credential_revisions LIMIT 1")
            ).scalar_one()
            assert canonical(restored) == canonical(run["report"])
            assert Fernet((directory / "master-key").read_text().encode()).decrypt(ciphertext)
        engine.dispose()
        refused = subprocess.run(
            [
                sys.executable,
                "-m",
                "contractlab.application.operations",
                "restore",
                "--archive",
                str(archive),
                "--key-file",
                str(key),
            ],
            env=dev.app_env(name),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert refused.returncode != 0 and "empty installation" in refused.stderr
        dev.up(name)
        with httpx.Client(
            base_url=target["origin"], trust_env=False, headers={"Origin": target["origin"]}
        ) as restored_client:
            response = restored_client.post(
                "/api/v1/auth/login",
                json={
                    "login": "operator",
                    "password": (directory / "operator-password").read_text(),
                },
            )
            assert response.status_code == 200
            assert restored_client.get("/api/v1/runs/" + run["id"]).json()["gate"] == "pass"
            assert restored_client.get("/api/v1/runs/" + run["id"] + "/export").status_code == 200
        (source["directory"] / "restore-evidence.json").write_text(
            json.dumps(
                {
                    "backup_sha256": result["sha256"],
                    "source_installation": source["config"]["installation_id"],
                    "target_installation": target["installation_id"],
                    "report_unchanged": True,
                    "credential_decrypt": True,
                    "existing_data_preserved": True,
                }
            )
        )
    finally:
        dev.down(name)
