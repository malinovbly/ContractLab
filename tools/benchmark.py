"""Fixed 20-case/40-request native benchmark with 100 synthetic history fixtures and five clients."""

import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import UUID, uuid4

import dev
import httpx
import psutil
from sqlalchemy import func, select, text

ROOT = dev.ROOT
sys.path.insert(0, str(ROOT / "backend/src"))


def main() -> None:
    name = "contractlab-test-perf-" + uuid4().hex[:8]
    dev.init(name, "test")
    os.environ.update(dev.app_env(name))
    cfg = dev.config(name)
    directory = dev.installation(name)
    durations = []
    latencies = []
    memory = []
    stop = threading.Event()
    try:
        dev.up(name)
        records = json.loads((directory / "processes.json").read_text())
        worker = next(record for record in records if record["label"] == "worker")
        process = psutil.Process(worker["pid"])
        assert str(process.create_time()) == worker["started"]
        process.kill()
        process.wait(10)
        (directory / "candidate-mode").write_text("fixed")
        with httpx.Client(
            base_url=cfg["origin"], trust_env=False, headers={"Origin": cfg["origin"]}, timeout=10
        ) as client:
            login = client.post(
                "/api/v1/auth/login",
                json={
                    "login": "operator",
                    "password": (directory / "operator-password").read_text(),
                },
            )
            login.raise_for_status()
            client.headers["X-CSRF-Token"] = login.json()["csrf"]
            response = client.post("/api/v1/demo-project")
            response.raise_for_status()
            project = response.json()
            revision = next(
                c
                for c in client.get(f"/api/v1/projects/{project['id']}/configurations").json()
                if c["id"] == project["configurations"]["fixed"]
            )
            config = revision["payload"]
            config["label"] = "20-case fixed benchmark"
            config["operations"][1]["positive"] = 10
            config["operations"][1]["negative"] = 0
            config["operations"][2]["positive"] = 0
            manuals = [
                {
                    "method": "GET",
                    "path": "/orders",
                    "actor": "alice",
                    "path_parameters": {},
                    "query": {"limit": limit},
                    "expected_status": 200,
                    "access": False,
                }
                for limit in range(11, 17)
            ]
            config["manual_cases"] = manuals + config["manual_cases"]
            response = client.post(f"/api/v1/projects/{project['id']}/configurations", json=config)
            response.raise_for_status()
            revision = response.json()
            from contractlab.adapters.crypto import encrypt
            from contractlab.adapters.database import transaction
            from contractlab.adapters.generation import input_violations
            from contractlab.adapters.models import Observation, Run, TestCase
            from contractlab.domain.openapi import digest, resolve

            old = resolve(json.loads((ROOT / "demo/specs/baseline.json").read_text()))
            cases = [
                {
                    "method": "GET",
                    "path": "/health",
                    "path_parameters": {},
                    "query": {},
                    "actor": "alice",
                    "mode": "positive",
                }
            ]
            cases += [
                {
                    "method": "GET",
                    "path": "/orders",
                    "path_parameters": {},
                    "query": {"limit": limit},
                    "actor": "alice",
                    "mode": "positive",
                }
                for limit in range(1, 11)
            ]
            cases += [{**case, "mode": "manual"} for case in config["manual_cases"]]
            assert len(cases) == 20
            for case in cases:
                case["violations"] = {
                    side: input_violations(case, old, config["fixtures"], side)
                    for side in ["baseline", "candidate"]
                }
                assert not any(case["violations"].values())
                case["id"] = digest(case)[:32]
            manifest = {
                "schema_version": 1,
                "source": "precomputed-benchmark-v1",
                "seed": 42,
                "engine": {
                    name: importlib.metadata.version(name)
                    for name in ["schemathesis", "hypothesis"]
                },
                "fixtures": config["fixtures"],
                "cases": cases,
                "generation_notes": [],
            }
            run_ids = []
            with transaction() as db:
                for _ in range(100):
                    db.add(
                        Run(
                            project_id=UUID(project["id"]),
                            config_id=UUID(revision["id"]),
                            seed=42,
                            status="failed",
                            gate="incomplete",
                            snapshot={
                                "mode": "release-check",
                                "fixture": "synthetic-performance-history",
                            },
                            coverage={"selected": 0, "executed": 0, "skipped": 0, "errors": 1},
                            report={
                                "schema_version": 1,
                                "mode": "release-check",
                                "status": "failed",
                                "gate": "incomplete",
                                "coverage": {
                                    "selected": 0,
                                    "executed": 0,
                                    "skipped": 0,
                                    "errors": 1,
                                },
                                "findings": [],
                                "fixture": "synthetic-performance-history",
                            },
                            finished_at=datetime.now(UTC),
                        )
                    )
            for _ in range(3):
                response = client.post(
                    f"/api/v1/projects/{project['id']}/runs",
                    json={"configuration_id": revision["id"]},
                    headers={"Idempotency-Key": str(uuid4())},
                )
                response.raise_for_status()
                run_ids.append(response.json()["id"])
            with transaction() as db:
                for run_id in run_ids:
                    row = db.get(Run, UUID(run_id))
                    row.manifest = encrypt(manifest)
                    row.manifest_digest = digest(manifest)
            with (directory / "worker.log").open("ab") as log:
                process = subprocess.Popen(
                    [str(dev.PYTHON), "-m", "contractlab.worker"],
                    cwd=ROOT,
                    env=dev.app_env(name),
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
            worker["pid"], worker["started"] = process.pid, dev.process_identity(process.pid)
            (directory / "processes.json").write_text(json.dumps(records))
            cookies = dict(client.cookies)

            def poller():
                samples = []
                with httpx.Client(
                    base_url=cfg["origin"], cookies=cookies, trust_env=False, timeout=5
                ) as reader:
                    while not stop.is_set():
                        started = time.monotonic()
                        result = reader.get(f"/api/v1/projects/{project['id']}/runs?limit=20")
                        result.raise_for_status()
                        samples.append((time.monotonic() - started) * 1000)
                        stop.wait(0.2)
                return samples

            with ThreadPoolExecutor(max_workers=5) as executor:
                clients = [executor.submit(poller) for _ in range(5)]
                try:
                    for run_id in run_ids:
                        deadline = time.monotonic() + 60
                        while time.monotonic() < deadline:
                            run = client.get("/api/v1/runs/" + run_id).json()
                            pids = set()
                            for record in records:
                                try:
                                    parent = psutil.Process(record["pid"])
                                    pids.add(parent.pid)
                                    pids.update(p.pid for p in parent.children(recursive=True))
                                except psutil.Error:
                                    pass
                            try:
                                postgres = psutil.Process(
                                    int(
                                        (directory / "pgdata/postmaster.pid")
                                        .read_text()
                                        .splitlines()[0]
                                    )
                                )
                                pids.add(postgres.pid)
                                pids.update(p.pid for p in postgres.children(recursive=True))
                            except psutil.Error:
                                pass
                            total = 0
                            for pid in pids:
                                try:
                                    total += psutil.Process(pid).memory_info().rss
                                except psutil.Error:
                                    pass
                            memory.append(total)
                            if run["status"] not in {"queued", "preparing", "running"}:
                                break
                            time.sleep(0.3)
                        assert run["gate"] == "pass", run.get("report")
                        assert run["coverage"]["executed"] == 20
                        durations.append(
                            (
                                datetime.fromisoformat(run["finished_at"])
                                - datetime.fromisoformat(run["started_at"])
                            ).total_seconds()
                        )
                finally:
                    stop.set()
                for future in clients:
                    latencies.extend(future.result())
            with transaction() as db:
                size = db.execute(text("SELECT pg_database_size(current_database())")).scalar_one()
                for run_id in run_ids:
                    count = db.scalar(
                        select(func.count())
                        .select_from(Observation)
                        .join(TestCase, TestCase.id == Observation.case_id)
                        .where(TestCase.run_id == UUID(run_id))
                    )
                    assert count == 40
            latencies.sort()
            p95 = latencies[int((len(latencies) - 1) * 0.95)]
            result = {
                "date": datetime.now(UTC).isoformat(),
                "platform": platform.platform(),
                "python": platform.python_version(),
                "logical_cpus": psutil.cpu_count(),
                "available_memory_at_end": psutil.virtual_memory().available,
                "workload_digest": digest(manifest),
                "logical_cases": 20,
                "requests_per_run": 40,
                "history_fixtures": 100,
                "clients": 5,
                "runs_seconds": durations,
                "api_samples": len(latencies),
                "api_p95_ms": p95,
                "runtime_peak_rss_bytes": max(memory),
                "database_bytes": size,
                "checks": {
                    "wall_time_under_30s": max(durations) < 30,
                    "api_p95_under_500ms": p95 < 500,
                    "runtime_under_6GiB": max(memory) <= 6 * 1024**3,
                },
                "limits": "one active run; two parallel requests; per-origin delay >=200ms after prior response; generator tested separately",
            }
            (ROOT / "docs/evidence/performance.json").write_text(
                json.dumps(result, indent=2), encoding="utf-8"
            )
            (directory / "benchmark-manifest.json").write_text(
                json.dumps(manifest), encoding="utf-8"
            )
            print(json.dumps(result))
            assert all(result["checks"].values())
    finally:
        stop.set()
        dev.down(name)


if __name__ == "__main__":
    main()
