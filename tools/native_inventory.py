"""Inventory approved, pre-existing PostgreSQL binary artifacts without redistributing them."""

import hashlib
import json
import os
from pathlib import Path
import subprocess

import dev


def main() -> None:
    files = []
    for directory in [dev.PG, dev.PG.parent / "lib"]:
        if not directory.exists():
            continue
        for file in directory.iterdir():
            if file.is_file() and (
                file.suffix.lower() in {".exe", ".dll"}
                or ".so" in file.name
                or file.name in {"postgres", "pg_dump", "pg_restore", "pg_ctl", "initdb", "psql"}
            ):
                files.append(
                    {
                        "file": file.relative_to(dev.PG.parent).as_posix(),
                        "bytes": file.stat().st_size,
                        "sha256": hashlib.file_digest(file.open("rb"), "sha256").hexdigest(),
                    }
                )
    version = subprocess.run(
        [str(dev.pg_binary("postgres")), "--version"], capture_output=True, text=True, check=True
    ).stdout.strip()
    archive = dev.ROOT / ".local/downloads/postgresql.zip"
    value = {
        "postgresql": version,
        "platform": os.name,
        "distribution_source": "https://www.enterprisedb.com/download-postgresql-binaries (linked by postgresql.org/download/windows)",
        "downloaded_bundle_sha256": hashlib.file_digest(archive.open("rb"), "sha256").hexdigest()
        if archive.exists()
        else None,
        "redistributed_in_source_archive": False,
        "license": "PostgreSQL License; bundled DLL licenses/notices require their own redistribution review",
        "files": files,
    }
    (dev.ROOT / "docs/evidence/native-artifacts.json").write_text(
        json.dumps(value, indent=2), encoding="utf-8"
    )
    print(json.dumps({"version": version, "binary_files": len(files), "redistributed": False}))


if __name__ == "__main__":
    main()
