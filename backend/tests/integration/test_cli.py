import json
import socket
import subprocess
import sys
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select

from contractlab.adapters.crypto import token_hash
from contractlab.adapters.database import transaction
from contractlab.adapters.models import ApiToken, AuthSession, Run, now
from contractlab.application.runs import reconcile


def test_cli_cancel_incomplete_auth_and_unavailable(client, demo_project, native_installation):
    from test_queue import stopped_worker

    directory = native_installation["directory"]
    token = client.post("/api/v1/auth/ci-tokens", json={"label": "CLI exits", "days": 1}).json()[
        "token"
    ]
    token_file = directory / "test-ci-token"
    token_file.write_text(token)
    config_file = directory / "cli-exits.json"
    config = {"server_url": native_installation["config"]["origin"], "token_file": str(token_file)}
    config_file.write_text(json.dumps(config))

    def code(run_id):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "contractlab.cli",
                "--config",
                str(config_file),
                "wait",
                run_id,
                "--timeout",
                "2",
            ],
            capture_output=True,
            timeout=15,
        )
        assert token.encode() not in result.stdout + result.stderr
        return result.returncode

    with stopped_worker(native_installation):

        def enqueue():
            result = client.post(
                f"/api/v1/projects/{demo_project['id']}/runs",
                json={"configuration_id": demo_project["configurations"]["broken"]},
                headers={"Idempotency-Key": str(uuid4())},
            )
            assert result.status_code == 202
            return result.json()["id"]

        cancelled_id = enqueue()
        assert client.post("/api/v1/runs/" + cancelled_id + "/cancel").status_code == 200
        assert code(cancelled_id) == 3
        expired_id = enqueue()
        with transaction() as db:
            db.get(Run, UUID(expired_id)).created_at = now() - timedelta(minutes=11)
        reconcile()
        assert code(expired_id) == 2
        with transaction() as db:
            db.scalar(
                select(ApiToken).where(ApiToken.token_hash == token_hash(token))
            ).expires_at = now() - timedelta(seconds=1)
        assert code(expired_id) == 2
        # A socket bound without listen gives an actual unavailable HTTP endpoint.
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            config["server_url"] = f"http://127.0.0.1:{reserved.getsockname()[1]}"
            config_file.write_text(json.dumps(config))
            assert code(expired_id) == 2


def test_expired_session_and_token_reject_cookie_fallback(client):
    token = client.post("/api/v1/auth/ci-tokens", json={"label": "Expiry", "days": 1}).json()[
        "token"
    ]
    with transaction() as db:
        db.scalar(select(ApiToken).where(ApiToken.token_hash == token_hash(token))).expires_at = (
            now() - timedelta(seconds=1)
        )
    assert (
        client.get("/api/v1/projects", headers={"Authorization": "Bearer " + token}).status_code
        == 401
    )
    assert client.get("/api/v1/projects").status_code == 200
    with transaction() as db:
        session = db.scalar(
            select(AuthSession).where(
                AuthSession.token_hash == token_hash(client.cookies["contractlab_session"])
            )
        )
        session.expires_at = now() - timedelta(seconds=1)
    response = client.get("/api/v1/projects")
    assert response.status_code == 401 and response.json()["code"] == "session_expired"
