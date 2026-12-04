import asyncio
import json
import logging
import os
import socket
import sys
import time
from contextlib import suppress
from dataclasses import asdict
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select

from contractlab.adapters.crypto import decrypt, redacted_shape
from contractlab.adapters.database import ready, transaction
from contractlab.adapters.generation import wire_parameters
from contractlab.adapters.logging import configure_logging
from contractlab.adapters.models import (
    CredentialRevision,
    EnvironmentRevision,
    FindingRecord,
    Run,
    SpecRevision,
)
from contractlab.adapters.process_limits import generation_job
from contractlab.adapters.transport import SafeTransport
from contractlab.application.configuration import preflight, scoped, target_policies
from contractlab.application.runs import (
    LostLease,
    claim,
    finalize,
    heartbeat,
    save_manifest,
    save_pair,
)
from contractlab.application.server import stopping
from contractlab.domain.comparison import apply_exceptions, compare_pair
from contractlab.domain.configuration import Configuration
from contractlab.domain.diff import contract_diff
from contractlab.domain.models import Coverage, Finding, Report, release_gate
from contractlab.domain.openapi import InputError, canonical, digest, resolve, walk
from contractlab.settings import settings

configure_logging("worker")
logger = logging.getLogger("contractlab.worker")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


def log(event: str, run_id: UUID | None = None, token: UUID | None = None, **kwargs: Any) -> None:
    logger.info(
        json.dumps(
            {
                "event": event,
                "run_id": str(run_id) if run_id else None,
                "attempt_id": str(token) if token else None,
                **kwargs,
            }
        )
    )


async def generation(document: dict, config: Configuration) -> dict:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "contractlab.adapters.generation",
        "child",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ, "PYTHONHASHSEED": "0"},
        limit=4 * 1024 * 1024,
    )
    try:
        with generation_job(process.pid):
            output, _ = await asyncio.wait_for(
                process.communicate(
                    canonical(
                        {"document": document, "configuration": config.model_dump(mode="json")}
                    ).encode()
                ),
                timeout=30,
            )
        if process.returncode or len(output) > 4 * 1024 * 1024:
            raise InputError("generation_failed")
        return json.loads(output)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


def get_headers(project_id: UUID, config: Configuration, side: str, actor: str) -> tuple[str, dict]:
    # Fresh transaction before every send enforces runtime revoke.
    with transaction() as db:
        env = db.get(EnvironmentRevision, getattr(config, side + "_environment"))
        if env is None or env.project_id != project_id:
            raise InputError("environment_missing")
        headers = {}
        if env.auth_mode != "none":
            credential_id = config.credentials.get(side, {}).get(actor)
            credential = db.get(CredentialRevision, credential_id) if credential_id else None
            if (
                credential is None
                or credential.revoked_at
                or credential.project_id != project_id
                or credential.environment_id != env.id
                or credential.actor != actor
            ):
                raise InputError("credential_revoked")
            value = decrypt(credential.ciphertext)
            headers["Authorization" if env.auth_mode == "bearer" else env.auth_header] = (
                "Bearer " + value if env.auth_mode == "bearer" else value
            )
        return env.base_url, headers


async def execute(run_id: UUID, token: UUID) -> None:
    started = time.monotonic()
    with transaction() as db:
        run = db.get(Run, run_id)
        if run is None or run.started_at is None:
            raise LostLease("Run is not claimed")
        config = Configuration.model_validate(run.snapshot["configuration"])
        preflight(db, run.project_id, config)
        project_id, started_at = run.project_id, run.started_at
        old = resolve(scoped(db, SpecRevision, config.baseline_spec, run.project_id).document)
        new = resolve(scoped(db, SpecRevision, config.candidate_spec, run.project_id).document)
        existing_manifest = decrypt(run.manifest) if run.manifest else None
    manifest = existing_manifest or await generation(old, config)
    if not manifest["cases"] or len(manifest["cases"]) > config.max_cases:
        raise InputError("case_budget")
    ids = save_manifest(run_id, token, manifest)
    coverage = Coverage(selected=len(manifest["cases"]))
    findings = contract_diff(old, new, ["GET " + o.path for o in config.operations]).findings
    baseline_defect = False
    next_send = {"baseline": 0.0, "candidate": 0.0}
    cfg = settings()
    public_keys = frozenset(
        key
        for document in [old, new]
        for _, node in walk(document)
        if isinstance(node, dict) and "properties" in node
        for key in node["properties"]
    )

    async def send(side: str, case: dict) -> dict:
        await asyncio.sleep(max(0, next_send[side] - time.monotonic()))
        if not heartbeat(run_id, token):
            raise asyncio.CancelledError()
        base, headers = get_headers(project_id, config, side, case["actor"])
        path, query = wire_parameters(case, manifest["fixtures"], side)
        transport = SafeTransport(
            target_policies(),
            mode=cfg.mode,
            demo_ports={cfg.ports["baseline"], cfg.ports["candidate"]},
        )
        result = await transport.get(
            base,
            path,
            query=query,
            headers=headers,
            deadline=min(10, 180 - (time.monotonic() - started)),
        )
        next_send[side] = time.monotonic() + 0.2
        return asdict(result)

    for case in manifest["cases"]:
        if time.monotonic() - started >= 180:
            raise InputError("run_deadline")
        operation = "GET " + case["path"]
        outcomes = await asyncio.gather(
            send("baseline", case), send("candidate", case), return_exceptions=True
        )
        evidence = {}
        pair_findings = []
        if any(isinstance(result, BaseException) for result in outcomes):
            if any(isinstance(result, asyncio.CancelledError) for result in outcomes):
                raise asyncio.CancelledError()
            coverage.errors += 1
            for side, result in zip(["baseline", "candidate"], outcomes, strict=True):
                if isinstance(result, BaseException):
                    if isinstance(result, LostLease):
                        raise result
                    code = result.code if isinstance(result, InputError) else "target_error"
                    evidence[side] = {"error": code}
                    pair_findings.append(
                        Finding(
                            "execution",
                            code,
                            operation,
                            "",
                            "error",
                            "Запрос не завершён; проверка неполная",
                            side,
                            case["id"],
                        )
                    )
                else:
                    evidence[side] = {
                        "status": result["status"],
                        "sample": redacted_shape(result["body"], allowed_keys=public_keys),
                        "elapsed_ms": result["elapsed_ms"],
                    }
        else:
            responses = [result for result in outcomes if isinstance(result, dict)]
            baseline, candidate = responses
            pair_findings, defect = compare_pair(
                operation, case, baseline, candidate, old, new, config
            )
            baseline_defect |= defect
            coverage.executed += 1
            evidence = {
                side: {
                    "status": result["status"],
                    "sample": redacted_shape(result["body"], allowed_keys=public_keys),
                    "elapsed_ms": result["elapsed_ms"],
                    "content_type": result["content_type"],
                }
                for side, result in zip(["baseline", "candidate"], responses, strict=True)
            }
        findings.extend(pair_findings)
        save_pair(run_id, token, ids[case["id"]], evidence, pair_findings, coverage)
        if coverage.errors:
            # Fail closed after a network/credential failure; never keep sending revoked secrets.
            break
    findings = apply_exceptions(findings, config, started_at)
    report = Report(
        mode="release-check",
        coverage=coverage,
        findings=findings,
        behavior="checked",
        access="checked",
    )
    report.gate = release_gate(
        cancelled=False, coverage=coverage, findings=findings, baseline_defect=baseline_defect
    )
    result = report.to_dict()
    result.update(
        {
            "run_id": str(run_id),
            "manifest_digest": digest(manifest),
            "engine": manifest["engine"],
            "generation_notes": manifest.get("generation_notes", []),
            "baseline_defect": baseline_defect,
        }
    )
    finalize(run_id, token, result)
    log("run_completed", run_id, token, gate=report.gate, coverage=asdict(coverage))


async def process_run(run_id: UUID, token: UUID) -> None:
    task = asyncio.create_task(execute(run_id, token))
    last_heartbeat = time.monotonic()
    try:
        while not task.done():
            await asyncio.sleep(0.3)
            if stopping():
                raise InputError("worker_shutdown")
            if time.monotonic() - last_heartbeat >= 5:
                if not heartbeat(run_id, token):
                    task.cancel()
                    raise asyncio.CancelledError()
                last_heartbeat = time.monotonic()
        await task
    except (Exception, asyncio.CancelledError) as exc:
        task.cancel()
        with suppress(Exception, asyncio.CancelledError):
            await task
        cancelled = isinstance(exc, asyncio.CancelledError)
        with transaction() as db:
            row = db.get(Run, run_id)
            if row is None:
                return
            coverage = Coverage(**row.coverage)
            findings = [
                Finding(**record.payload)
                for record in db.scalars(
                    select(FindingRecord).where(FindingRecord.run_id == run_id)
                )
            ]
        coverage.errors += 0 if cancelled else 1
        report = Report(
            mode="release-check",
            status="cancelled" if cancelled else "failed",
            gate="cancelled" if cancelled else "incomplete",
            coverage=coverage,
            findings=findings,
        ).to_dict()
        report["stop_reason"] = (
            "cancelled"
            if cancelled
            else exc.code
            if isinstance(exc, InputError)
            else "worker_error"
        )
        try:
            finalize(run_id, token, report, status=report["status"])
        except Exception:
            pass  # Reconciler will mark interrupted; stale attempt cannot write.
        log(
            "run_stopped",
            run_id,
            token,
            reason=report["stop_reason"],
            error_type=type(exc).__name__,
        )


async def main() -> None:
    if not ready():
        raise RuntimeError("Database schema mismatch")
    worker_id = socket.gethostname() + "-" + str(uuid4())
    log("worker_started")
    while True:
        if stopping():
            return
        try:
            job = claim(worker_id)
            if job:
                await process_run(*job)
            else:
                await asyncio.sleep(0.5)
        except Exception as exc:
            log("worker_storage_unavailable", error_type=type(exc).__name__)
            await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
