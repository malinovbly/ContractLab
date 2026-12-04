import copy
from datetime import timedelta
from uuid import UUID, uuid4

from contractlab.adapters.database import transaction
from contractlab.adapters.models import Run, now
from contractlab.application.admin import retention


def test_parent_retention_preserves_replay_and_idempotency_window(
    client, demo_project, native_installation
):
    from test_release import wait

    p = demo_project
    path = f"/api/v1/projects/{p['id']}/runs"
    key = str(uuid4())
    parent = client.post(
        path,
        json={"configuration_id": p["configurations"]["broken"]},
        headers={"Idempotency-Key": key},
    )
    assert parent.status_code == 202
    parent = wait(client, parent.json())
    assert parent["gate"] == "regression"
    (native_installation["directory"] / "candidate-mode").write_text("fixed")
    replay = client.post(
        "/api/v1/runs/" + parent["id"] + "/replay",
        json={"candidate_spec": p["specs"]["candidate-fixed"]},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert replay.status_code == 202
    child = wait(client, replay.json())
    assert child["gate"] == "pass"
    old_report = copy.deepcopy(child["report"])
    with transaction() as db:
        db.get(Run, UUID(parent["id"])).created_at = now() - timedelta(days=31)
    assert retention()["removed"] >= 1
    assert client.get("/api/v1/runs/" + parent["id"]).status_code == 404
    kept = client.get("/api/v1/runs/" + child["id"]).json()
    assert kept["parent_run_id"] == parent["id"] and kept["report"] == old_report
    assert kept["manifest_digest"] == parent["manifest_digest"]
    repeated = client.post(
        path,
        json={"configuration_id": p["configurations"]["broken"]},
        headers={"Idempotency-Key": key},
    )
    assert repeated.status_code == 410 and repeated.json()["code"] == "idempotency_result_expired"
    assert (
        client.post(
            path,
            json={"configuration_id": p["configurations"]["fixed"]},
            headers={"Idempotency-Key": key},
        ).status_code
        == 409
    )


def test_revocation_during_preparing_stops_new_sends(client, demo_project):
    from test_release import wait

    p = demo_project
    prefix = f"/api/v1/projects/{p['id']}"
    credentials = client.get(prefix + "/credentials").json()
    response = client.post(
        prefix + "/runs",
        json={"configuration_id": p["configurations"]["broken"]},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 202
    for credential in credentials:
        assert (
            client.post(prefix + "/credentials/" + credential["id"] + "/revoke").status_code == 200
        )
    run = wait(client, response.json())
    assert run["gate"] == "incomplete"
    assert run["coverage"]["executed"] == 0
    assert (
        run["report"].get("stop_reason") in {"credential_invalid", "credential_revoked"}
    ) or any(f["rule_id"] == "credential_revoked" for f in run["report"]["findings"])


def test_unused_old_revision_gc_preserves_configured_revisions(
    client, demo_project, native_installation
):
    from contractlab.adapters.models import CredentialRevision, EnvironmentRevision, SpecRevision

    p = demo_project
    prefix = f"/api/v1/projects/{p['id']}"
    response = client.post(
        prefix + "/environments",
        json={
            "label": "Unused old environment",
            "base_url": native_installation["config"]["origin"].replace(
                str(native_installation["config"]["ports"]["api"]),
                str(native_installation["config"]["ports"]["baseline"]),
            ),
        },
    )
    assert response.status_code == 201
    environment = response.json()
    response = client.post(
        prefix + "/credentials",
        json={
            "environment_id": environment["id"],
            "actor": "unused",
            "value": "synthetic-unused-token",
        },
    )
    assert response.status_code == 201
    credential = response.json()
    with transaction() as db:
        db.get(EnvironmentRevision, UUID(environment["id"])).created_at = now() - timedelta(days=31)
        db.get(CredentialRevision, UUID(credential["id"])).created_at = now() - timedelta(days=31)
        protected = db.get(SpecRevision, UUID(p["specs"]["baseline"]))
        protected.created_at = now() - timedelta(days=31)
    result = retention()
    assert result["unused_revisions_removed"] == 2
    with transaction() as db:
        assert db.get(EnvironmentRevision, UUID(environment["id"])) is None
        assert db.get(CredentialRevision, UUID(credential["id"])) is None
        assert db.get(SpecRevision, UUID(p["specs"]["baseline"])) is not None
