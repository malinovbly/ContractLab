"""Offline clean-copy rehearsal using an existing runtime, approved PG binaries and cached packages."""

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4
import zipfile

import dev


def main() -> None:
    from release import build

    root = dev.ROOT
    archive = build()
    directory = root / ".local" / ("clean-" + uuid4().hex[:10])
    source = directory / "source"
    source.mkdir(parents=True)
    started = time.monotonic()
    with zipfile.ZipFile(archive) as bundle:
        for item in bundle.infolist():
            if not (source / item.filename).resolve().is_relative_to(source.resolve()):
                raise ValueError("Unsafe archive path")
        bundle.extractall(source)
    env = os.environ.copy()
    env["CONTRACTLAB_PG_BIN"] = str(dev.PG)
    env["PIP_CACHE_DIR"] = str(directory / "pip-cache")
    python = source / ".venv/Scripts/python.exe"
    commands = [
        [sys.executable, "-m", "venv", str(source / ".venv")],
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--no-index",
            "--find-links",
            str(root / ".local/wheels-windows"),
            "--require-hashes",
            "--only-binary=:all:",
            "-r",
            "backend/requirements-dev.lock",
        ],
        [dev.NPM, "ci", "--offline", "--ignore-scripts", "--cache", str(root / ".local/npm-cache")],
        [str(python), "tools/dev.py", "frontend-build"],
        [str(python), "tools/dev.py", "check"],
        [str(python), "tools/dev.py", "test-e2e"],
    ]
    records = []
    for index, command in enumerate(commands):
        cwd = source / "frontend" if index == 2 else source
        with (directory / f"command-{index}.log").open("w", encoding="utf-8") as stream:
            result = subprocess.run(
                command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT
            )
        records.append({"step": index, "exit_code": result.returncode})
        if result.returncode:
            print(
                json.dumps({"failed_step": index, "log": str(directory / f"command-{index}.log")})
            )
            raise SystemExit(result.returncode)
    summary = {
        "date": datetime.now(UTC).isoformat(),
        "archive": archive.name,
        "new_source_directory": directory.name,
        "new_venv": True,
        "new_native_test_cluster": True,
        "offline_dependency_install": True,
        "runtime_prerequisites_reused": [
            "Python3.14",
            "Node24/npm",
            "approved PostgreSQL17 binaries",
            "Chromium headless shell",
        ],
        "commands": records,
        "elapsed_seconds": time.monotonic() - started,
        "scope": "Windows clean project copy, not empty OS or Linux",
    }
    (root / "docs/evidence/clean-start.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
