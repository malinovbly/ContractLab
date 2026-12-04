from uuid import uuid4

import pytest
from pydantic import ValidationError

from contractlab.domain.configuration import Configuration


def base():
    return {
        "baseline_spec": str(uuid4()),
        "candidate_spec": str(uuid4()),
        "baseline_environment": str(uuid4()),
        "candidate_environment": str(uuid4()),
        "operations": [{"path": "/x", "positive": 1, "negative": 0}],
    }


@pytest.mark.parametrize(
    "change",
    [
        {"operations": [{"path": "/x"}, {"path": "/x"}]},
        {"max_cases": 1, "operations": [{"path": "/x", "positive": 2, "negative": 0}]},
        {"manual_cases": [{"path": "/other", "expected_status": 200}]},
        {"manual_cases": [{"path": "/x", "expected_status": 200, "owner_pointer": "/*"}]},
        {"credentials": {"unknown": {}}},
        {
            "ignore": [
                {"operation": "GET /other", "pointer": "/x", "reason": "Expected dynamic field"}
            ]
        },
        {"ignore": [{"operation": "GET /x", "pointer": "", "reason": "Cannot ignore root"}]},
        {
            "exceptions": [
                {
                    "operation": "GET /x",
                    "pointer": "/p",
                    "rule_id": "D03",
                    "reason": "Accepted migration",
                    "author": "operator",
                    "expires_at": "2027-01-01T00:00:00",
                }
            ]
        },
        {"operations": [{"path": "/x", "method": "POST"}]},
        {"manual_cases": [{"path": "/x", "expected_status": 200}] * 21},
        {"operations": [{"path": f"/x/{index}"} for index in range(21)]},
        {"max_cases": 321},
    ],
)
def test_invalid_configuration_is_rejected_before_execution(change):
    with pytest.raises(ValidationError):
        Configuration.model_validate({**base(), **change})


def test_exact_320_case_budget_is_supported():
    data = base()
    data["operations"] = [
        {"path": f"/x/{index}", "positive": 10, "negative": 5} for index in range(20)
    ]
    data["manual_cases"] = [
        {"path": "/x/0", "expected_status": 200, "query": {"i": index}} for index in range(20)
    ]
    config = Configuration.model_validate(data)
    assert sum(o.positive + o.negative for o in config.operations) + len(config.manual_cases) == 320
