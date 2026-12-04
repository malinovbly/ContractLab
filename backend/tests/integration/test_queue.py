import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from uuid import uuid4

import httpx
import psutil
import pytest
from sqlalchemy import func, select

from contractlab.adapters.database import transaction
from contractlab.adapters.models import Observation, Run, RunAttempt, now
from contractlab.application.runs import (
    LostLease,
    claim,
    finalize,
    reconcile,
    save_manifest,
    save_pair,
)
from contractlab.domain.models import Coverage, Report


@contextmanager
def stopped_worker(installation):
    import dev

    path = installation["directory"] / "processes.json"
    records = json.loads(path.read_text())
    record = next(r for r in records if r["label"] == "worker")
    process = psutil.Process(record["pid"])
    assert str(process.create_time()) == record["started"]
    process.kill()
    process.wait(10)
    try:
        yield
    finally:
        with (installation["directory"] / "worker.log").open("ab") as stream:
            process = subprocess.Popen(
                [str(dev.PYTHON), "-m", "contractlab.worker"],
                cwd=dev.ROOT,
                env=dev.app_env(installation["name"]),
                stdout=stream,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        record["pid"], record["started"] = process.pid, dev.process_identity(process.pid)
        path.write_text(json.dumps(records))


def test_concurrent_queue_cap_idempotency_and_cancel(client, demo_project, native_installation):
    p = demo_project
    origin = native_installation["config"]["origin"]
    with stopped_worker(native_installation):
        cookies = dict(client.cookies)
        headers = dict(client.headers)
        keys = [str(uuid4()) for _ in range(24)]

        def enqueue(key):
            with httpx.Client(
                base_url=origin, trust_env=False, cookies=cookies, headers=headers, timeout=15
            ) as submitter:
                return key, submitter.post(
                    f"/api/v1/projects/{p['id']}/runs",
                    json={"configuration_id": p["configurations"]["broken"]},
                    headers={"Idempotency-Key": key},
                )

        with ThreadPoolExecutor(max_workers=8) as executor:
            responses = list(executor.map(enqueue, keys))
        accepted = [
            (key, response.json()) for key, response in responses if response.status_code == 202
        ]
        assert len(accepted) == 20
        assert sum(response.status_code == 429 for _, response in responses) == 4
        key, first = accepted[0]
        duplicate = client.post(
            f"/api/v1/projects/{p['id']}/runs",
            json={"configuration_id": p["configurations"]["broken"]},
            headers={"Idempotency-Key": key},
        )
        assert duplicate.status_code == 202 and duplicate.json()["id"] == first["id"]
        for _, run in accepted:
            cancelled = client.post("/api/v1/runs/" + run["id"] + "/cancel")
            assert cancelled.status_code == 200 and cancelled.json()["gate"] == "cancelled"


def test_two_claims_and_stale_write_fencing(client, demo_project, native_installation):
    p = demo_project
    with stopped_worker(native_installation):
        response = client.post(
            f"/api/v1/projects/{p['id']}/runs",
            json={"configuration_id": p["configurations"]["broken"]},
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert response.status_code == 202
        with ThreadPoolExecutor(max_workers=2) as executor:
            claims = list(executor.map(claim, ["worker-A", "worker-B"]))
        jobs = [job for job in claims if job]
        assert len(jobs) == 1
        run_id, token = jobs[0]
        case = {
            "id": "stable",
            "path": "/health",
            "mode": "positive",
            "actor": "alice",
            "method": "GET",
            "query": {},
            "path_parameters": {},
        }
        ids = save_manifest(
            run_id,
            token,
            {"cases": [case], "fixtures": {}, "schema_version": 1, "seed": 1, "engine": {}},
        )
        with transaction() as db:
            attempt = db.scalar(select(RunAttempt).where(RunAttempt.run_id == run_id))
            attempt.lease_until = now() - timedelta(seconds=1)
        with pytest.raises(LostLease):
            save_pair(
                run_id, token, ids["stable"], {"baseline": {"status": 200}}, [], Coverage(1, 1)
            )
        reconcile()
        report = Report(mode="release-check", gate="pass", coverage=Coverage(1, 1)).to_dict()
        with pytest.raises(LostLease):
            finalize(run_id, token, report)
        with transaction() as db:
            row = db.get(Run, run_id)
            assert row.status == "interrupted" and row.gate == "incomplete"
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(Observation)
                    .where(Observation.case_id == ids["stable"])
                )
                == 0
            )


def test_killed_only_worker_is_reconciled_by_live_api(client, demo_project, native_installation):

    p = demo_project
    response = client.post(
        f"/api/v1/projects/{p['id']}/runs",
        json={"configuration_id": p["configurations"]["broken"]},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 202
    run_id = response.json()["id"]
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        row = client.get("/api/v1/runs/" + run_id).json()
        if row["status"] == "preparing":
            break
        time.sleep(0.05)
    assert row["status"] == "preparing"
    with stopped_worker(native_installation):
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            row = client.get("/api/v1/runs/" + run_id).json()
            if row["status"] == "interrupted":
                break
            time.sleep(0.5)
        assert row["status"] == "interrupted" and row["gate"] == "incomplete"
        assert row["report"]["stop_reason"] == "worker_lease_expired"
        assert client.get("/health/ready").status_code == 200
