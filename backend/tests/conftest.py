"""Real process/DB fixtures. Never target a developer installation or database."""

import os
import sys
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))


@pytest.fixture(scope="session")
def native_installation():
    import dev

    name = "contractlab-test-" + uuid4().hex[:12]
    dev.init(name, "test")
    cfg = dev.config(name)
    assert cfg["mode"] == "test" and name.startswith("contractlab-test-")
    prior = os.environ.get("CONTRACTLAB_CONFIG")
    os.environ.update(dev.app_env(name))
    from contractlab.settings import settings

    settings.cache_clear()
    try:
        dev.up(name)
        yield {
            "name": name,
            "config": cfg,
            "directory": dev.installation(name),
        }
    finally:
        from contractlab.adapters.database import engine

        engine().dispose()
        engine.cache_clear()
        settings.cache_clear()
        dev.down(name)
        if prior:
            os.environ["CONTRACTLAB_CONFIG"] = prior
        else:
            os.environ.pop("CONTRACTLAB_CONFIG", None)


@pytest.fixture
def client(native_installation):
    cfg = native_installation["config"]
    (native_installation["directory"] / "candidate-mode").write_text("broken")
    with httpx.Client(
        base_url=cfg["origin"], headers={"Origin": cfg["origin"]}, trust_env=False, timeout=10
    ) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={
                "login": "operator",
                "password": (native_installation["directory"] / "operator-password").read_text(),
            },
        )
        assert response.status_code == 200, response.text
        client.headers["X-CSRF-Token"] = response.json()["csrf"]
        yield client


@pytest.fixture
def demo_project(client):
    response = client.post("/api/v1/demo-project")
    assert response.status_code == 201, response.text
    return response.json()
