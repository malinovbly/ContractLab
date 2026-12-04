"""Bounded upload parser process; user documents cannot block the API event loop."""

import asyncio
import base64
import json
import sys

from contractlab.adapters.process_limits import generation_job
from contractlab.domain.openapi import MAX_UPLOAD, InputError, canonical, import_spec


async def parse_upload(raw: bytes, secrets: tuple[str, ...]) -> dict:
    if len(raw) > MAX_UPLOAD:
        raise InputError("upload_limit", message="Спецификация больше 2 МиБ")
    if sum(len(value) for value in secrets) > 65536:
        raise InputError(
            "secret_scan_budget",
            message="Слишком много credential revisions для безопасного импорта",
        )
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "contractlab.adapters.importer",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        with generation_job(process.pid):
            output, _ = await asyncio.wait_for(
                process.communicate(
                    canonical({"raw": base64.b64encode(raw).decode(), "secrets": secrets}).encode()
                ),
                timeout=5,
            )
        if process.returncode or len(output) > 4 * 1024 * 1024:
            raise InputError("parser_failed")
        value = json.loads(output)
        if "error" in value:
            raise InputError(
                value["error"]["code"], value["error"]["pointer"], value["error"]["message"]
            )
        return value
    except TimeoutError as exc:
        raise InputError("parse_deadline", message="Превышено время разбора спецификации") from exc
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


def deny_network(event: str, args: tuple) -> None:
    if event.startswith("socket.") and event != "socket.gethostname":
        raise RuntimeError("Import network access is forbidden")


if __name__ == "__main__":
    payload = json.loads(sys.stdin.buffer.read(4 * 1024 * 1024))
    sys.addaudithook(deny_network)
    try:
        result = import_spec(
            base64.b64decode(payload["raw"], validate=True), tuple(payload["secrets"])
        )
        result.pop("expanded")
    except InputError as exc:
        result = {"error": {"code": exc.code, "pointer": exc.pointer, "message": exc.message}}
    sys.stdout.buffer.write(canonical(result).encode("utf-8"))
