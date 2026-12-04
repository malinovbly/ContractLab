"""Native project dispatcher. No shell execution, global installation, or containers."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
PG = Path(
    os.environ.get("CONTRACTLAB_PG_BIN", str(ROOT / ".local" / "postgresql" / "pgsql" / "bin"))
)
NPM = shutil.which("npm.cmd" if os.name == "nt" else "npm")


def pg_binary(name: str) -> Path:
    return PG / (name + (".exe" if os.name == "nt" else ""))


def run(argv, *, cwd=ROOT, env=None, check=True, **kwargs):
    if Path(str(argv[0])).name.lower() in {"npm", "npm.cmd"}:
        env = (env or os.environ).copy()
        env["npm_config_cache"] = str(ROOT / ".local/npm-cache")
    return subprocess.run([str(x) for x in argv], cwd=cwd, env=env, check=check, **kwargs)


def private_directory(path):
    sys.path.insert(0, str(ROOT / "backend/src"))
    from contractlab.adapters.private_files import secure_directory

    secure_directory(path)


def installation(name):
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,48}", name):
        raise ValueError("Installation ID: 3–49 lowercase letters, digits, hyphens")
    return ROOT / ".local" / name


def config(name):
    return json.loads((installation(name) / "config.json").read_text())


def app_env(name):
    env = os.environ.copy()
    env["CONTRACTLAB_CONFIG"] = str(installation(name) / "config.json")
    env["PYTHONPATH"] = str(ROOT / "backend" / "src") + os.pathsep + str(ROOT)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["CONTRACTLAB_CLI_CONFIG"] = str(installation(name) / "cli.json")
    env["PIP_CACHE_DIR"] = str(ROOT / ".local" / "pip-cache")
    return env


def free_ports(count):
    sockets = []
    try:
        for _ in range(count):
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            sockets.append(sock)
        return [s.getsockname()[1] for s in sockets]
    finally:
        for sock in sockets:
            sock.close()


def init(name, mode):
    directory = installation(name)
    if (directory / "config.json").exists():
        print("Already initialized; existing keys and ports preserved:", name)
        return
    if mode not in {"demo", "test"}:
        raise ValueError("Production init requires reviewed external TLS/egress/ACL configuration")
    private_directory(directory)
    ports = dict(zip(["api", "db", "baseline", "candidate"], free_ports(4), strict=True))
    for key, value in {
        "db-password": secrets.token_urlsafe(32),
        "operator-password": secrets.token_urlsafe(24),
        "master-key": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        "demo-alice": secrets.token_urlsafe(24),
        "demo-bob": secrets.token_urlsafe(24),
        "demo-admin": secrets.token_urlsafe(24),
    }.items():
        secret_file = directory / key
        with secret_file.open("x", encoding="utf-8") as stream:
            stream.write(value)
        if os.name != "nt":
            secret_file.chmod(0o600)
    installation_id = str(uuid.uuid4())
    cfg = {
        "installation_id": installation_id,
        "mode": mode,
        "ports": ports,
        "directory": str(directory),
        "db_name": "contractlab_" + installation_id.replace("-", ""),
        "db_user": "contractlab",
        "operator_login": "operator",
        "origin": f"http://127.0.0.1:{ports['api']}",
        "allowlist": [
            {
                "origin": f"http://127.0.0.1:{ports[side]}",
                "prefix": "/",
                "ips": ["127.0.0.1"],
                "demo": True,
            }
            for side in ["baseline", "candidate"]
        ],
    }
    (directory / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    (directory / "candidate-mode").write_text("broken")
    print("Initialized", name, "with private project files and distinct ports", ports)


def pg_extract():
    archive = ROOT / ".local" / "downloads" / "postgresql.zip"
    checksum = archive.with_suffix(".sha256").read_text().lower()
    actual = hashlib.file_digest(archive.open("rb"), "sha256").hexdigest()
    if actual not in checksum:
        raise ValueError("PostgreSQL checksum mismatch")
    destination = PG.parents[1]
    if PG.exists():
        print("Existing PostgreSQL binaries preserved")
        return
    with zipfile.ZipFile(archive) as bundle:
        for item in bundle.infolist():
            resolved = (destination / item.filename).resolve()
            if not resolved.is_relative_to(destination.resolve()):
                raise ValueError("Unsafe archive path")
        bundle.extractall(destination)
    run([pg_binary("postgres"), "--version"])


def db_up(name):
    cfg = config(name)
    directory = installation(name)
    data = directory / "pgdata"
    if not data.exists():
        run(
            [
                pg_binary("initdb"),
                "-D",
                data,
                "-U",
                cfg["db_user"],
                "--pwfile",
                directory / "db-password",
                "--auth=scram-sha-256",
                "--encoding=UTF8",
                "--locale=C",
            ]
        )
        with (data / "postgresql.conf").open("a") as stream:
            stream.write(
                f"\nlisten_addresses = '127.0.0.1'\nport = {cfg['ports']['db']}\nmax_connections = 30\nshared_buffers = '64MB'\n"
            )
    result = run([pg_binary("pg_ctl"), "-D", data, "status"], check=False, capture_output=True)
    started = bool(result.returncode)
    if started:
        run([pg_binary("pg_ctl"), "-D", data, "-l", directory / "postgres.log", "-w", "start"])
    env = app_env(name)
    run([PYTHON, "-m", "contractlab.adapters.database", "create"], env=env)
    return started


def probe(name):
    url = config(name)["origin"] + "/health/ready"
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            result = json.load(response)
        return result.get("status") == "ready"
    except OSError, urllib.error.URLError:
        return False


def process_identity(pid):
    # start time protects against killing a recycled PID. psutil is project-local.
    script = "import psutil,sys; p=psutil.Process(int(sys.argv[1])); print(p.create_time())"
    result = run([PYTHON, "-c", script, str(pid)], capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def up(name):
    directory = installation(name)
    if (directory / "processes.json").exists():
        records = json.loads((directory / "processes.json").read_text())
        if any(process_identity(p["pid"]) == p["started"] for p in records):
            if probe(name):
                print("Already ready:", config(name)["origin"])
                return
            raise ValueError("Owned processes already exist; use down before restarting")
    stop_file = directory / "stop-request"
    if stop_file.exists():
        stop_file.unlink()
    db_up(name)
    run([PYTHON, "-m", "alembic", "upgrade", "head"], cwd=ROOT / "backend", env=app_env(name))
    run([PYTHON, "-m", "contractlab.application.admin", "bootstrap"], env=app_env(name))
    cfg = config(name)
    records = []
    commands = [
        ("api", ["-m", "contractlab.application.server", "api"]),
        ("worker", ["-m", "contractlab.worker"]),
    ]
    if cfg["mode"] in {"demo", "test"}:
        commands += [
            (side, ["-m", "contractlab.application.server", side])
            for side in ["baseline", "candidate"]
        ]

    try:
        for label, args in commands:
            with (directory / f"{label}.log").open("ab") as stream:
                process = subprocess.Popen(
                    [str(PYTHON), *args],
                    cwd=ROOT,
                    env=app_env(name),
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
            records.append(
                {"label": label, "pid": process.pid, "started": process_identity(process.pid)}
            )
            (directory / "processes.json").write_text(json.dumps(records))
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if probe(name):
                print("Ready:", cfg["origin"])
                return
            time.sleep(0.3)
        raise RuntimeError("Readiness failed; sanitized logs in installation directory")
    except BaseException:
        down(name)
        raise


def down(name):
    directory = installation(name)
    record_file = directory / "processes.json"
    if record_file.exists():
        cfg = config(name)
        (directory / "stop-request").write_text(cfg["installation_id"], encoding="utf-8")
        records = json.loads(record_file.read_text())
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            alive = [
                record
                for record in records
                if record["started"] and process_identity(record["pid"]) == record["started"]
            ]
            if not alive:
                break
            time.sleep(0.2)
        for record in records:
            if record["started"] and process_identity(record["pid"]) == record["started"]:
                print("Forcing owned process after graceful deadline:", record["label"])
                run(
                    [
                        PYTHON,
                        "-c",
                        "import psutil,sys; p=psutil.Process(int(sys.argv[1])); children=p.children(recursive=True); [c.terminate() for c in children]; p.terminate(); p.wait(15)",
                        str(record["pid"]),
                    ],
                    check=False,
                    capture_output=True,
                )
        record_file.unlink()
    data = directory / "pgdata"
    if data.exists():
        result = run([pg_binary("pg_ctl"), "-D", data, "status"], check=False, capture_output=True)
        if result.returncode == 0:
            run([pg_binary("pg_ctl"), "-D", data, "-m", "fast", "-w", "stop"])
    print("Stopped owned installation:", name)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "cli":
        forwarded = sys.argv[2:]
        name = "contractlab-demo"
        if "--installation" in forwarded:
            index = forwarded.index("--installation")
            name = forwarded[index + 1]
            forwarded = forwarded[:index] + forwarded[index + 2 :]
        sys.exit(
            run(
                [PYTHON, "-m", "contractlab.cli", *forwarded], env=app_env(name), check=False
            ).returncode
        )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "doctor",
            "init",
            "pg-extract",
            "db-up",
            "migrate",
            "up",
            "down",
            "probe",
            "demo-seed",
            "demo-reset",
            "check",
            "format",
            "lint",
            "typecheck",
            "test-unit",
            "test-api",
            "test-integration",
            "test-e2e",
            "frontend-build",
            "api-types",
            "cli",
            "backup",
            "restore",
            "release",
            "retention",
            "ci-token",
        ],
    )
    parser.add_argument("--installation", default="contractlab-demo")
    parser.add_argument("--mode", choices=["demo", "test", "production"], default="demo")
    parser.add_argument("--candidate", choices=["broken", "fixed"], default="broken")
    parser.add_argument(
        "--hold",
        action="store_true",
        help="Keep native processes alive in this terminal; Ctrl+C stops owned processes",
    )
    args, extra = parser.parse_known_args()
    name, command = args.installation, args.command
    env = app_env(name)
    if command == "doctor":
        print(
            json.dumps(
                {
                    "python": sys.version,
                    "executable": sys.executable,
                    "project_python": PYTHON.exists(),
                    "node": shutil.which("node"),
                    "npm": NPM,
                    "git": shutil.which("git"),
                    "project_postgresql": (pg_binary("postgres")).exists(),
                },
                indent=2,
            )
        )
    elif command == "init":
        init(name, args.mode)
    elif command == "pg-extract":
        pg_extract()
    elif command == "db-up":
        db_up(name)
    elif command == "up":
        up(name)
        if args.hold:
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
            finally:
                down(name)
    elif command == "down":
        down(name)
    elif command == "probe":
        sys.exit(0 if probe(name) else 1)
    elif command == "migrate":
        run([PYTHON, "-m", "alembic", "upgrade", "head"], cwd=ROOT / "backend", env=env)
    elif command in {"demo-seed", "demo-reset"}:
        if config(name)["mode"] not in {"demo", "test"}:
            raise ValueError("Demo commands forbidden")
        (installation(name) / "candidate-mode").write_text(args.candidate)
        run([PYTHON, "-m", "contractlab.application.admin", command], env=env)
    elif command == "frontend-build":
        run([NPM, "run", "build"], cwd=ROOT / "frontend")
    elif command == "api-types":
        run([PYTHON, ROOT / "tools/api_types.py", *extra], env=env)
    elif command == "release":
        run([PYTHON, ROOT / "tools/release.py"], env=env)
    elif command in {"backup", "restore", "retention", "ci-token"}:
        started = db_up(name)
        try:
            module = (
                "contractlab.application.operations"
                if command in {"backup", "restore"}
                else "contractlab.application.admin"
            )
            run([PYTHON, "-m", module, command, *extra], env=env)
        finally:
            if started:
                run(
                    [
                        pg_binary("pg_ctl"),
                        "-D",
                        installation(name) / "pgdata",
                        "-m",
                        "fast",
                        "-w",
                        "stop",
                    ]
                )
    elif command == "format":
        run([PYTHON, "-m", "ruff", "format", "src", "tests"], cwd=ROOT / "backend")
        run([PYTHON, "-m", "ruff", "check", "--fix", "src", "tests"], cwd=ROOT / "backend")
        run([NPM, "run", "format"], cwd=ROOT / "frontend")
    elif command in {
        "check",
        "lint",
        "typecheck",
        "test-unit",
        "test-api",
        "test-integration",
        "test-e2e",
    }:
        if command in {"check", "lint"}:
            run([PYTHON, "-m", "ruff", "format", "--check", "src", "tests"], cwd=ROOT / "backend")
            run([PYTHON, "-m", "ruff", "check", "src", "tests"], cwd=ROOT / "backend")
        if command in {"check", "typecheck"}:
            run([PYTHON, "-m", "mypy"], cwd=ROOT / "backend")
        if command in {"check", "test-unit", "test-api", "test-integration"}:
            scope = {
                "test-unit": "tests/unit",
                "test-api": "tests/integration/test_release.py",
                "test-integration": "tests/integration",
            }.get(command, "tests/unit")
            run([PYTHON, "-m", "pytest", scope, *extra], cwd=ROOT / "backend", env=env)
        if command == "check":
            run([NPM, "run", "check"], cwd=ROOT / "frontend")
        if command == "test-e2e":
            if not name.startswith("contractlab-test-"):
                name = "contractlab-test-" + uuid.uuid4().hex[:12]
            init(name, "test")
            try:
                up(name)
                run(
                    [NPM, "run", "test:e2e", "--", *extra], cwd=ROOT / "frontend", env=app_env(name)
                )
            finally:
                down(name)
    elif command == "cli":
        sys.exit(run([PYTHON, "-m", "contractlab.cli", *extra], env=env, check=False).returncode)
    else:
        run([PYTHON, "-m", "contractlab.application.admin", command, *extra], env=env)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
