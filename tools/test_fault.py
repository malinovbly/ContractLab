"""Stop only the registered candidate of an isolated test installation for E2E."""

import json
from pathlib import Path
import sys

import psutil


def main() -> None:
    config_path = Path(sys.argv[1]).resolve()
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    directory = Path(cfg["directory"]).resolve()
    root = Path(__file__).resolve().parents[1]
    if cfg["mode"] != "test" or not directory.is_relative_to(root / ".local"):
        raise SystemExit("Fault injection is limited to project test installations")
    record = next(
        item
        for item in json.loads((directory / "processes.json").read_text())
        if item["label"] == "candidate"
    )
    process = psutil.Process(record["pid"])
    if str(process.create_time()) != record["started"]:
        raise SystemExit("Process identity changed")
    children = process.children(recursive=True)
    for child in children:
        child.terminate()
    process.terminate()
    psutil.wait_procs([*children, process], timeout=10)
    print("Stopped registered test candidate")


if __name__ == "__main__":
    main()
