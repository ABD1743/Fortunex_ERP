import pytest

from fortunex.platform.approvals.domain.rules import (
    RequestStatus,
    attributes_errors,
    condition_errors,
    condition_matches,
)


@pytest.mark.parametrize(
    ("condition", "attributes", "expected"),
    [
        ({}, {}, True),
        ({}, {"order_type": "FOB"}, True),
        ({"order_type": "CMPT"}, {"order_type": "CMPT"}, True),
        ({"order_type": "CMPT"}, {"order_type": "cmpt"}, True),
        ({"order_type": "CMPT"}, {"order_type": "FOB"}, False),
        ({"order_type": "CMPT"}, {}, False),
        ({"order_type": ["FOB", "CMPT"]}, {"order_type": "FOB"}, True),
        ({"order_type": "CMPT", "price_term": "DDP"}, {"order_type": "CMPT", "price_term": "FOB"}, False),
        ({"is_revision": True}, {"is_revision": True}, True),
        ({"buyer_count": 2}, {"buyer_count": 2}, True),
    ],
)
def test_condition_matching(condition, attributes, expected):
    assert condition_matches(condition, attributes) is expected


@pytest.mark.parametrize(
    "condition",
    [[], "CMPT", {"Order Type": "CMPT"}, {"order_type": []}, {"order_type": {"a": 1}}, {"x": [1, None]}],
)
def test_invalid_conditions_are_reported(condition):
    assert condition_errors(condition)


def test_valid_condition_has_no_errors():
    assert condition_errors({"order_type": ["FOB", "CMPT"], "is_revision": False}) == []


def test_attribute_values_must_be_scalars():
    assert attributes_errors({"business_team_id": "abc", "amount": 12.5, "flag": None}) == []
    assert attributes_errors({"nested": {"a": 1}})
    assert attributes_errors({"Bad-Key": 1})
    assert attributes_errors(["not", "a", "mapping"])


def test_only_pending_is_not_final():
    assert [s for s in RequestStatus if not s.is_final] == [RequestStatus.PENDING]
