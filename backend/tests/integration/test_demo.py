"""Independent demo oracle: direct HTTP assertions, without ContractLab runner/diff."""

import httpx


def test_demo_reset_and_independent_defects(native_installation):
    cfg = native_installation["config"]
    directory = native_installation["directory"]
    headers = {
        actor: {"Authorization": "Bearer " + (directory / ("demo-" + actor)).read_text()}
        for actor in ["alice", "bob", "admin"]
    }
    with httpx.Client(trust_env=False, timeout=5) as client:
        baseline = f"http://127.0.0.1:{cfg['ports']['baseline']}"
        candidate = f"http://127.0.0.1:{cfg['ports']['candidate']}"
        assert client.get(baseline + "/health").json() == {"status": "ok"}
        assert client.get(candidate + "/orders/c-900").status_code == 401
        for _ in range(2):
            (directory / "candidate-mode").write_text("broken")
            old = client.get(baseline + "/orders/b-100", headers=headers["alice"])
            broken = client.get(candidate + "/orders/c-900", headers=headers["alice"])
            assert old.status_code == 200 and broken.status_code == 202
            assert old.json()["currency"] == "RUB" and "currency" not in broken.json()
            assert type(old.json()["total"]) is int and type(broken.json()["total"]) is str
            assert client.get(candidate + "/orders", headers=headers["alice"]).status_code == 422
            assert (
                client.get(candidate + "/orders/c-900", headers=headers["bob"]).status_code == 200
            )
            assert client.get(baseline + "/orders/b-100", headers=headers["bob"]).status_code == 403
            (directory / "candidate-mode").write_text("fixed")
            fixed = client.get(candidate + "/orders/c-900", headers=headers["alice"])
            assert fixed.status_code == 200
            assert fixed.json()["id"] == "c-900" and fixed.json()["owner"] == "alice"
            assert fixed.json()["currency"] == "RUB" and type(fixed.json()["total"]) is int
            assert (
                client.get(candidate + "/orders/c-900", headers=headers["bob"]).status_code == 403
            )
            assert (
                client.get(candidate + "/orders/c-900", headers=headers["admin"]).status_code == 200
            )
            assert client.get(candidate + "/orders", headers=headers["alice"]).status_code == 200
            assert (
                client.get(candidate + "/orders?limit=0", headers=headers["alice"]).status_code
                == 422
            )
            second = client.get(candidate + "/orders/c-900", headers=headers["alice"]).json()
            assert second["request_id"] != fixed.json()["request_id"]
            assert second["updated_at"] != fixed.json()["updated_at"]
            assert (
                client.post(candidate + "/orders/c-900", headers=headers["alice"]).status_code
                == 405
            )
