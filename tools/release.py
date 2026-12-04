"""Create a source + built UI candidate, excluding private state and dependency caches."""

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def build() -> Path:
    subprocess.run(
        [str(ROOT / ".venv/Scripts/python.exe"), str(ROOT / "tools/check_secrets.py")],
        cwd=ROOT,
        check=True,
    )
    names = (
        subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        )
        .stdout.decode()
        .split("\0")
    )
    target = ROOT / ".local/releases"
    target.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    archive = target / f"contractlab-0.1.0-{stamp}-source.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for name in names:
            if name and (ROOT / name).is_file():
                bundle.write(ROOT / name, name)
        for file in (ROOT / "frontend/dist").rglob("*"):
            if file.is_file():
                bundle.write(file, file.relative_to(ROOT).as_posix())
        for file in (ROOT / ".local/notices").glob("*.txt"):
            bundle.write(file, "LICENSES/" + file.name)
    manifest = {
        "version": "0.1.0",
        "status": "local-candidate",
        "created_at": datetime.now(UTC).isoformat(),
        "git_commit": subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip(),
        "working_tree_dirty": bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        ),
        "sha256": hashlib.file_digest(archive.open("rb"), "sha256").hexdigest(),
        "bytes": archive.stat().st_size,
        "prerequisites": [
            "existing Python3.14",
            "existing Node24/npm for builds",
            "approved native PostgreSQL17 binaries",
            "existing browser for E2E",
        ],
        "unverified": [
            "native Linux runtime",
            "production TLS/egress/account controls",
            "external backup host",
            "hosted CI",
        ],
        "contains_secrets": False,
    }
    archive.with_suffix(".manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest))
    return archive


if __name__ == "__main__":
    build()
