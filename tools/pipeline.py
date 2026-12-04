"""Native local quality/release pipeline. Missing prerequisites and failed gates return nonzero."""

import json
import os
from pathlib import Path
import subprocess
import sys

import dev


def main() -> None:
    root = dev.ROOT
    directory = root / "work"
    directory.mkdir(exist_ok=True)
    if not dev.PYTHON.exists() or not dev.pg_binary("postgres").exists() or not dev.NPM:
        raise SystemExit(
            "Blocked: provision existing Python/Node and approved PostgreSQL binaries before the pipeline"
        )
    dev.init("contractlab-test-schema", "test")
    commands = [
        ([str(dev.PYTHON), "-m", "ruff", "format", "--check", "src", "tests"], root / "backend"),
        ([str(dev.PYTHON), "-m", "ruff", "check", "src", "tests"], root / "backend"),
        ([str(dev.PYTHON), "-m", "mypy"], root / "backend"),
        (
            [
                str(dev.PYTHON),
                "tools/dev.py",
                "api-types",
                "--installation",
                "contractlab-test-schema",
                "--check",
            ],
            root,
        ),
        ([dev.NPM, "run", "check"], root / "frontend"),
        ([dev.NPM, "run", "build"], root / "frontend"),
        (
            [
                str(dev.PYTHON),
                "-m",
                "pytest",
                "backend/tests",
                "-q",
                "--cov=contractlab",
                "--cov-config=backend/pyproject.toml",
                "--cov-report=json:work/coverage.json",
                "--cov-report=xml:work/coverage.xml",
                "--junitxml=work/backend.xml",
            ],
            root,
        ),
        ([str(dev.PYTHON), "tools/dev.py", "test-e2e"], root),
        (["node", "tools/check-diagrams.mjs"], root),
        ([str(dev.PYTHON), "tools/supply.py"], root),
        (["node", "tools/frontend-inventory.mjs"], root),
        (
            [
                str(dev.PYTHON),
                "-m",
                "pip_audit",
                "--disable-pip",
                "--no-deps",
                "-r",
                "backend/requirements-dev.lock",
                "--vulnerability-service",
                "osv",
                "--timeout",
                "10",
                "--cache-dir",
                ".local/pip-audit-cache",
                "--progress-spinner",
                "off",
                "-f",
                "json",
                "-o",
                "work/pip-audit.json",
            ],
            root,
        ),
        ([dev.NPM, "audit", "--audit-level=high", "--json"], root / "frontend"),
        ([str(dev.PYTHON), "tools/check_secrets.py"], root),
    ]
    results = []
    for index, (command, cwd) in enumerate(commands):
        env = os.environ.copy()
        env["PIP_CACHE_DIR"] = str(root / ".local/pip-cache")
        env["npm_config_cache"] = str(root / ".local/npm-cache")
        with (directory / f"pipeline-{index}.log").open("w", encoding="utf-8") as stream:
            result = subprocess.run(
                command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT
            )
        results.append(
            {"step": index, "exit_code": result.returncode, "log": f"work/pipeline-{index}.log"}
        )
        print(json.dumps(results[-1]), flush=True)
        if result.returncode:
            raise SystemExit(result.returncode)
    coverage = json.loads((directory / "coverage.json").read_text())
    domain = [
        value["summary"]
        for name, value in coverage["files"].items()
        if "/domain/" in name.replace("\\", "/")
    ]
    branch = (
        sum(value["covered_branches"] for value in domain)
        / sum(value["num_branches"] for value in domain)
        * 100
    )
    checks = {
        "backend_statements_at_least_75": coverage["totals"]["percent_statements_covered"] >= 75,
        "critical_domain_branches_at_least_85": branch >= 85,
    }
    result = {
        "steps": results,
        "quality_gates": checks,
        "critical_domain_branch_percent": branch,
        "backend_statement_percent": coverage["totals"]["percent_statements_covered"],
        "hosted_ci": "not_run",
        "linux_runtime": "not_verified",
    }
    (root / "docs/evidence/pipeline.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    if not all(checks.values()):
        raise SystemExit("Coverage gate not met; evidence preserved")
    dev.run([dev.PYTHON, root / "tools/release.py"])


if __name__ == "__main__":
    main()
