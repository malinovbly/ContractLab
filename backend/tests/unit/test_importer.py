import asyncio
import json
from pathlib import Path

import pytest

from contractlab.adapters.importer import parse_upload
from contractlab.domain.openapi import InputError


def test_parser_process_preserves_utf8_and_rejects_secrets_in_keys(monkeypatch):
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv("PYTHONPATH", str(root / "backend/src"))
    document = json.loads((root / "demo/specs/baseline.json").read_text())
    document["info"]["title"] = "Заказы 🧪"
    result = asyncio.run(parse_upload(json.dumps(document, ensure_ascii=False).encode("utf-8"), ()))
    assert result["document"]["info"]["title"] == "Заказы 🧪"
    assert "expanded" not in result
    document["x-CANARY-PII-do-not-store"] = "value"
    with pytest.raises(InputError) as error:
        asyncio.run(parse_upload(json.dumps(document).encode(), ()))
    assert error.value.code == "sensitive_input"
    assert "CANARY" not in error.value.pointer
