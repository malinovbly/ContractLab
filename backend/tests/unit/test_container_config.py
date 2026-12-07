"""Owner-run packaging config tests; these do not invoke any container tooling."""

from pathlib import Path
from uuid import uuid4

import pytest
from deploy.docker.runtime import PORTS, SECRET_NAMES, initialize

from contractlab.settings import Settings

ROOT = Path(__file__).resolve().parents[3]


def directory():
    return ROOT / ".local" / ("contractlab-test-container-" + uuid4().hex[:12])


def test_initialization_preserves_existing_secrets_and_supported_settings(capsys):
    target = directory()
    initialize(target)
    initial = {name: (target / name).read_bytes() for name in SECRET_NAMES}
    config = Settings.model_validate_json((target / "config.json").read_text())
    assert config.mode == "demo" and config.ports == PORTS
    assert config.origin == "http://127.0.0.1:8000"
    assert {rule["origin"] for rule in config.allowlist} == {
        "http://127.0.0.1:8001",
        "http://127.0.0.1:8002",
    }
    initialize(target)
    assert initial == {name: (target / name).read_bytes() for name in SECRET_NAMES}
    public = capsys.readouterr().out.encode()
    assert not any(value in public for value in initial.values())
    assert (target / "candidate-mode").read_text() == "broken"


def test_partial_initialization_does_not_replace_existing_files():
    target = directory()
    target.mkdir(parents=True)
    marker = target / "db-password"
    original = uuid4().hex
    marker.write_text(original)
    with pytest.raises(ValueError, match="Incomplete initialization"):
        initialize(target)
    assert marker.read_text() == original
    assert not (target / "config.json").exists()


def test_incompatible_or_missing_secret_volume_is_not_reinitialized():
    target = directory()
    initialize(target)
    password = (target / "operator-password").read_bytes()
    path = target / "config.json"
    config = Settings.model_validate_json(path.read_text())
    config.origin = "http://127.0.0.1:9000"
    path.write_text(config.model_dump_json())
    with pytest.raises(ValueError, match="incompatible demo settings"):
        initialize(target)
    assert (target / "operator-password").read_bytes() == password
    config.origin = "http://127.0.0.1:8000"
    path.write_text(config.model_dump_json())
    # Rename only this test-created secret, preserving its contents.
    (target / "demo-admin").rename(target / "demo-admin.saved")
    with pytest.raises(ValueError, match="missing secrets"):
        initialize(target)
    assert not (target / "demo-admin").exists()
