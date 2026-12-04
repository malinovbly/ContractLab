"""Run two test installations alongside a fresh synthetic demo without touching developer data."""

import json
from uuid import uuid4

import httpx

import dev


def main() -> None:
    suffix = uuid4().hex[:8]
    names = ["contractlab-test-isolation-" + side + "-" + suffix for side in ["demo", "a", "b"]]
    configs = []
    try:
        for index, name in enumerate(names):
            dev.init(name, "demo" if index == 0 else "test")
            dev.up(name)
            configs.append(dev.config(name))
        assert len({port for cfg in configs for port in cfg["ports"].values()}) == 12
        assert len({cfg["db_name"] for cfg in configs}) == 3
        project_ids = []
        for name, cfg in zip(names[1:], configs[1:], strict=True):
            with httpx.Client(
                base_url=cfg["origin"], headers={"Origin": cfg["origin"]}, trust_env=False
            ) as client:
                response = client.post(
                    "/api/v1/auth/login",
                    json={
                        "login": "operator",
                        "password": (dev.installation(name) / "operator-password").read_text(),
                    },
                )
                response.raise_for_status()
                client.headers["X-CSRF-Token"] = response.json()["csrf"]
                response = client.post("/api/v1/projects", json={"name": "Isolated " + name})
                response.raise_for_status()
                project_ids.append(response.json()["id"])
                rows = client.get("/api/v1/projects").json()["items"]
                assert len(rows) == 1 and rows[0]["id"] == project_ids[-1]
        assert project_ids[0] != project_ids[1]
        assert all(dev.probe(name) for name in names)
        dev.down(names[1])
        assert not dev.probe(names[1])
        assert dev.probe(names[0]) and dev.probe(names[2])
        result = {
            "installations": 3,
            "test_installations": 2,
            "alongside_fresh_synthetic_demo": True,
            "distinct_ports": 12,
            "distinct_database_names": 3,
            "independent_project_data": True,
            "stopping_test_a_preserved_demo_and_test_b": True,
            "developer_installation_accessed": False,
        }
        (dev.ROOT / "docs/evidence/isolation.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
        print(json.dumps(result))
    finally:
        for name in reversed(names):
            if (dev.installation(name) / "config.json").exists():
                dev.down(name)


if __name__ == "__main__":
    main()
