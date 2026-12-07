"""Optional owner-run Docker demo: persistent initialization and migration barrier.

This does not enable the production profile or relax the worker target policy.
"""

import argparse
import base64
import os
import secrets
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from contractlab.adapters.private_files import secure_directory
from contractlab.settings import Settings, settings

ROOT = Path(__file__).resolve().parents[2]
PORTS = {"api": 8000, "db": 5432, "baseline": 8001, "candidate": 8002}
SECRET_NAMES = (
    "db-password",
    "operator-password",
    "master-key",
    "demo-alice",
    "demo-bob",
    "demo-admin",
)


def initialize(directory: Path) -> None:
    secure_directory(directory)
    config_path = directory / "config.json"
    if config_path.exists():
        existing = Settings.model_validate_json(config_path.read_text(encoding="utf-8"))
        if (
            existing.directory != directory
            or existing.mode != "demo"
            or existing.ports != PORTS
            or existing.origin != "http://127.0.0.1:8000"
        ):
            raise ValueError(
                "Existing volume has incompatible demo settings; data preserved"
            )
        if not all((directory / name).is_file() for name in SECRET_NAMES):
            raise ValueError(
                "Existing volume is missing secrets; refusing to replace keys"
            )
        print("Existing demo keys and configuration preserved", flush=True)
        return
    if any(directory.iterdir()):
        raise ValueError("Incomplete initialization detected; existing files preserved")
    for name in SECRET_NAMES:
        value = (
            base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
            if name == "master-key"
            else secrets.token_urlsafe(32)
        )
        with os.fdopen(
            os.open(directory / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
            "w",
            encoding="utf-8",
        ) as stream:
            stream.write(value)
    config = Settings(
        installation_id=str(uuid4()),
        mode="demo",
        ports=PORTS.copy(),
        directory=directory,
        db_name="contractlab_" + uuid4().hex,
        db_user="contractlab",
        operator_login="operator",
        origin="http://127.0.0.1:8000",
        allowlist=[
            {
                "origin": f"http://127.0.0.1:{PORTS[side]}",
                "prefix": "/",
                "ips": ["127.0.0.1"],
                "demo": True,
            }
            for side in ["baseline", "candidate"]
        ],
    )
    with os.fdopen(
        os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
        "w",
        encoding="utf-8",
    ) as stream:
        stream.write(config.model_dump_json(indent=2))
    (directory / "candidate-mode").write_text("broken", encoding="utf-8")
    print("Demo initialized; credentials remain in the private volume", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["initialize", "migrate", "candidate"])
    parser.add_argument("mode", nargs="?", choices=["broken", "fixed"])
    args = parser.parse_args()
    if args.command == "initialize":
        initialize(Path(os.environ["CONTRACTLAB_CONFIG"]).parent)
    elif args.command == "migrate":
        subprocess.run(
            [sys.executable, "-m", "contractlab.adapters.database", "create"],
            check=True,
        )
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT / "backend",
            check=True,
        )
        subprocess.run(
            [sys.executable, "-m", "contractlab.application.admin", "bootstrap"],
            check=True,
        )
    else:
        if args.mode is None or settings().mode != "demo":
            parser.error(
                "An explicit broken/fixed mode and demo installation are required"
            )
        (settings().directory / "candidate-mode").write_text(
            args.mode, encoding="utf-8"
        )
        print("Synthetic candidate mode:", args.mode)


if __name__ == "__main__":
    main()
