import json

from test_comparison import config, response, spec

from contractlab.adapters.crypto import redacted_shape
from contractlab.domain.comparison import compare_pair


def test_unknown_body_keys_and_values_never_escape_evidence():
    marker = "CANARY-PII-never-store"
    body = {"updated_at": marker, marker: marker}
    assert marker not in json.dumps(redacted_shape(body, allowed_keys=frozenset({"updated_at"})))
    findings, _ = compare_pair(
        "GET /x",
        {"id": "one", "mode": "manual"},
        response({"updated_at": "safe"}),
        response(body),
        spec(),
        spec(),
        config(),
    )
    assert marker not in json.dumps([f.__dict__ for f in findings])
    assert any("[redacted-key]" in f.pointer for f in findings)
