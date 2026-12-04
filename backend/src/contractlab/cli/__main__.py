import argparse
import json
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx

CODES = {"pass": 0, "regression": 1, "incomplete": 2, "cancelled": 3}


def main() -> int:
    parser = argparse.ArgumentParser(description="ContractLab release-check client")
    parser.add_argument("--config", type=Path, default=os.environ.get("CONTRACTLAB_CLI_CONFIG"))
    commands = parser.add_subparsers(dest="command", required=True)
    submit = commands.add_parser("run")
    submit.add_argument("--project", required=True)
    submit.add_argument("--configuration", required=True)
    submit.add_argument("--key", default=None)
    wait = commands.add_parser("wait")
    wait.add_argument("run_id")
    report = commands.add_parser("report")
    report.add_argument("run_id")
    report.add_argument("--format", choices=["json", "html"], default="json")
    report.add_argument("--output", type=Path, required=True)
    replay = commands.add_parser("replay")
    replay.add_argument("run_id")
    replay.add_argument("--candidate-spec")
    replay.add_argument("--key", default=None)
    for command in [submit, wait, replay]:
        command.add_argument("--timeout", type=float, default=240)
    args = parser.parse_args()
    if not args.config:
        print("A private --config file with server_url/token_file is required", file=sys.stderr)
        return 2
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        token = Path(config["token_file"]).read_text(encoding="utf-8").strip()
        with httpx.Client(
            base_url=config["server_url"],
            headers={"Authorization": "Bearer " + token},
            timeout=10,
            trust_env=False,
            follow_redirects=False,
        ) as client:
            if args.command == "report":
                response = client.get(
                    f"/api/v1/runs/{args.run_id}/export", params={"format": args.format}
                )
                response.raise_for_status()
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_bytes(response.content)
                return 0
            if args.command == "run":
                response = client.post(
                    f"/api/v1/projects/{args.project}/runs",
                    json={"configuration_id": args.configuration},
                    headers={"Idempotency-Key": args.key or str(uuid4())},
                )
                response.raise_for_status()
                run = response.json()
                run_id = run["id"]
            elif args.command == "replay":
                response = client.post(
                    f"/api/v1/runs/{args.run_id}/replay",
                    json={"candidate_spec": args.candidate_spec} if args.candidate_spec else {},
                    headers={"Idempotency-Key": args.key or str(uuid4())},
                )
                response.raise_for_status()
                run = response.json()
                run_id = run["id"]
            else:
                run_id = args.run_id
            deadline = time.monotonic() + min(max(args.timeout, 0.1), 3600)
            while time.monotonic() < deadline:
                response = client.get("/api/v1/runs/" + run_id)
                response.raise_for_status()
                run = response.json()
                if run.get("mode") != "release-check":
                    return 2
                if run["status"] not in {"queued", "preparing", "running"}:
                    print(
                        json.dumps(
                            {
                                "run_id": run_id,
                                "gate": run["gate"],
                                "status": run["status"],
                                "coverage": run["coverage"],
                            }
                        )
                    )
                    return CODES.get(run["gate"], 2)
                time.sleep(min(1, max(0, deadline - time.monotonic())))
            print(json.dumps({"run_id": run_id, "error": "wait_deadline"}))
            return 2
    except httpx.HTTPError, OSError, ValueError, KeyError:
        print("ContractLab request/configuration failed; no automatic resubmit", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
