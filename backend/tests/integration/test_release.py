import copy
import json
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import jsonschema


def submit(client, project, config):
    response = client.post(
        f"/api/v1/projects/{project}/runs",
        json={"configuration_id": config},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 202, response.text
    assert response.headers["Location"].endswith(response.json()["id"])
    assert "Idempotency-Expires-At" in response.headers
    return response.json()


def wait(client, run):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        response = client.get("/api/v1/runs/" + run["id"])
        assert response.status_code == 200
        result = response.json()
        if result["status"] not in {"queued", "preparing", "running"}:
            return result
        time.sleep(0.2)
    raise AssertionError("Run did not reach terminal state")


def test_broken_fixed_replay_export_and_cli(client, demo_project, native_installation):
    project = demo_project
    broken = wait(client, submit(client, project["id"], project["configurations"]["broken"]))
    assert broken["gate"] == "regression", broken["report"]
    assert broken["coverage"] == {"selected": 8, "executed": 8, "skipped": 0, "errors": 0}
    assert any(
        f["category"] == "access" and f["side"] == "candidate" for f in broken["report"]["findings"]
    )
    old_report = copy.deepcopy(broken["report"])
    (native_installation["directory"] / "candidate-mode").write_text("fixed")
    replay = client.post(
        "/api/v1/runs/" + broken["id"] + "/replay",
        json={"candidate_spec": project["specs"]["candidate-fixed"]},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert replay.status_code == 202, replay.text
    fixed = wait(client, replay.json())
    assert fixed["gate"] == "pass", fixed["report"]
    assert fixed["manifest_digest"] == broken["manifest_digest"]
    assert fixed["parent_run_id"] == broken["id"]
    assert client.get("/api/v1/runs/" + broken["id"]).json()["report"] == old_report
    root = Path(__file__).resolve().parents[3]
    schema = json.loads((root / "docs/report.schema.json").read_text())
    jsonschema.validate(fixed["report"], schema)
    for run in [broken, fixed]:
        for format in ["json", "html"]:
            exported = client.get(
                "/api/v1/runs/" + run["id"] + "/export", params={"format": format}
            )
            assert exported.status_code == 200
            assert "attachment" in exported.headers["content-disposition"]
            for actor in ["alice", "bob", "admin"]:
                assert (
                    native_installation["directory"] / ("demo-" + actor)
                ).read_text() not in exported.text
    token = client.post(
        "/api/v1/auth/ci-tokens", json={"label": "integration CLI", "days": 1}
    ).json()["token"]
    token_file = native_installation["directory"] / "test-ci-token"
    token_file.write_text(token)
    config_file = native_installation["directory"] / "test-cli.json"
    config_file.write_text(
        json.dumps(
            {"server_url": native_installation["config"]["origin"], "token_file": str(token_file)}
        )
    )
    for run, code in [(broken, 1), (fixed, 0)]:
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "contractlab.cli",
                "--config",
                str(config_file),
                "wait",
                run["id"],
                "--timeout",
                "2",
            ],
            env=__import__("dev").app_env(native_installation["name"]),
            capture_output=True,
            text=True,
        )
        assert process.returncode == code, process.stderr


def test_auth_csrf_ci_scope_revoke_and_rate_limit(client, demo_project, native_installation):
    origin = native_installation["config"]["origin"]
    with httpx.Client(base_url=origin, trust_env=False, timeout=5) as anonymous:
        assert anonymous.get("/api/v1/projects").status_code == 401
        assert anonymous.get("/health/live").json() == {"status": "live"}
        for _ in range(5):
            assert (
                anonymous.post(
                    "/api/v1/auth/login",
                    headers={"Origin": origin},
                    json={"login": "unknown-ratelimit", "password": "wrong"},
                ).status_code
                == 401
            )
        assert (
            anonymous.post(
                "/api/v1/auth/login",
                headers={"Origin": origin},
                json={"login": "unknown-ratelimit", "password": "wrong"},
            ).status_code
            == 429
        )
    assert (
        client.post(
            "/api/v1/projects", headers={"Origin": "https://evil.example"}, json={"name": "bad"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/projects", headers={"X-CSRF-Token": "wrong"}, json={"name": "bad"}
        ).status_code
        == 403
    )
    issued = client.post("/api/v1/auth/ci-tokens", json={"label": "CI test", "days": 1}).json()
    with httpx.Client(
        base_url=origin, headers={"Authorization": "Bearer " + issued["token"]}, trust_env=False
    ) as ci:
        assert ci.get("/api/v1/projects").status_code == 200
        assert ci.post("/api/v1/projects", json={"name": "bad"}).status_code == 403
        credentials = ci.get(f"/api/v1/projects/{demo_project['id']}/credentials").json()
        assert all("ciphertext" not in c and "value" not in c for c in credentials)
        assert (
            ci.post(
                f"/api/v1/projects/{demo_project['id']}/credentials/{credentials[0]['id']}/revoke"
            ).status_code
            == 403
        )
        assert client.delete("/api/v1/auth/ci-tokens/" + issued["id"]).status_code == 200
        assert ci.get("/api/v1/projects").status_code == 401
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/projects").status_code == 401


def test_idempotency_archive_and_scope(client, demo_project):
    p = demo_project
    path = f"/api/v1/projects/{p['id']}/runs"
    key = str(uuid4())
    payload = {"configuration_id": p["configurations"]["broken"]}
    one = client.post(path, json=payload, headers={"Idempotency-Key": key})
    two = client.post(path, json=payload, headers={"Idempotency-Key": key})
    assert one.status_code == two.status_code == 202 and one.json()["id"] == two.json()["id"]
    assert (
        client.post(
            path,
            json={"configuration_id": p["configurations"]["fixed"]},
            headers={"Idempotency-Key": key},
        ).status_code
        == 409
    )
    assert (
        client.delete(f"/api/v1/projects/{p['id']}", params={"confirm": p["name"]}).status_code
        == 409
    )
    assert client.post("/api/v1/runs/" + one.json()["id"] + "/cancel").status_code == 200
    terminal = wait(client, one.json())
    assert terminal["gate"] == "cancelled"
    assert client.patch(f"/api/v1/projects/{p['id']}", json={"archived": True}).status_code == 200
    assert (
        client.post(path, json=payload, headers={"Idempotency-Key": str(uuid4())}).status_code
        == 409
    )
    other = client.post("/api/v1/projects", json={"name": "Other project"}).json()
    assert (
        client.post(
            f"/api/v1/projects/{other['id']}/contract-diffs",
            json={
                "baseline_spec": p["specs"]["baseline"],
                "candidate_spec": p["specs"]["candidate-fixed"],
            },
        ).status_code
        == 422
    )


def test_revoked_credentials_and_target_policy(client, demo_project, native_installation):
    p = demo_project
    prefix = f"/api/v1/projects/{p['id']}"
    credentials = client.get(prefix + "/credentials").json()
    credential = credentials[0]
    assert client.post(prefix + "/credentials/" + credential["id"] + "/revoke").status_code == 200
    assert client.post(prefix + "/credentials/" + credential["id"] + "/revoke").status_code == 200
    revision = client.get(prefix + "/configurations").json()[0]
    response = client.post(prefix + "/preflight", json=revision["payload"])
    assert response.status_code == 422 and response.json()["code"] == "credential_invalid"
    for url in [
        "http://169.254.169.254/latest",
        "http://127.0.0.1:" + str(native_installation["config"]["ports"]["api"]),
        "file:///etc/passwd",
        "http://2130706433/",
        "http://localhost:80/",
    ]:
        assert (
            client.post(
                prefix + "/environments", json={"label": "Forbidden", "base_url": url}
            ).status_code
            == 422
        )


def test_import_and_export_injection(client, demo_project):
    p = demo_project
    prefix = f"/api/v1/projects/{p['id']}"
    for raw in [
        b"openapi: 3.0.3\nx: &a [1]\ny: *a",
        b'{"openapi":"3.1.0"}',
        b"x" * (2 * 1024 * 1024 + 1),
    ]:
        response = client.post(prefix + "/specs", files={"file": ("bad.yaml", raw)})
        assert response.status_code in {413, 422}
        assert "Traceback" not in response.text
    from contractlab.adapters.reports import render_html

    text = render_html(
        {
            "mode": "contract-only",
            "gate": "regression",
            "coverage": {"selected": 1, "executed": 1, "skipped": 0, "errors": 0},
            "schema_version": 1,
            "findings": [
                {
                    "category": "contract",
                    "rule_id": "D01",
                    "severity": "breaking",
                    "operation": "<script>alert(1)</script>",
                    "pointer": "/",
                    "message": "<img src=x onerror=alert(1)>",
                    "side": "candidate",
                }
            ],
        }
    )
    assert "<script>" not in text and "<img src=x" not in text
