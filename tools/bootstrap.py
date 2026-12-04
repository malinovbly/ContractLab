"""Project-only dependency bootstrap; requires pre-existing Python/Node/PostgreSQL tools."""

import os
import shutil
import subprocess
import sys

import dev


def main() -> None:
    if sys.version_info < (3, 14):
        raise SystemExit("Blocked: existing Python 3.14 is required; no runtime is downloaded")
    if not dev.NPM or not shutil.which("node") or not dev.pg_binary("postgres").exists():
        raise SystemExit(
            "Blocked: provision existing Node/npm and approved PostgreSQL binary path (CONTRACTLAB_PG_BIN)"
        )
    if not dev.PYTHON.exists():
        subprocess.run([sys.executable, "-m", "venv", str(dev.ROOT / ".venv")], check=True)
    env = os.environ.copy()
    env["PIP_CACHE_DIR"] = str(dev.ROOT / ".local/pip-cache")
    env["npm_config_cache"] = str(dev.ROOT / ".local/npm-cache")
    subprocess.run(
        [
            str(dev.PYTHON),
            "-m",
            "pip",
            "install",
            "--require-hashes",
            "--only-binary=:all:",
            "-r",
            "backend/requirements-dev.lock",
        ],
        cwd=dev.ROOT,
        env=env,
        check=True,
    )
    subprocess.run(
        [dev.NPM, "ci", "--ignore-scripts"], cwd=dev.ROOT / "frontend", env=env, check=True
    )


if __name__ == "__main__":
    main()
