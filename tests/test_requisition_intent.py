from copy import deepcopy

import pytest
from fixture_query.requisition_intent.service import execute, inspect, schema
from fixture_query.requisition_intent.contracts import StageInputError


from conftest import value_at


BASE_INPUT = {
    "dimensions": {"status": "READY", "eligible": [25.4], "tolerance": 0.1},
    "coatings": [
        {"choices": ["ar"], "negated": False, "span": [17, 19]},
        {"choices": ["bare"], "negated": True, "span": [22, 24]},
    ],
}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def test_requisition_intent_reference(inputs):
    payload = execute(inputs)
    assert value_at(payload, "decision") == "ISSUE_FILTER"
    assert value_at(payload, "constraints.include") == ["ar"]
    assert value_at(payload, "constraints.exclude") == ["bare"]


def test_failure_to_identify_coating_masks_the_result(inputs):
    amendment = {"coatings": []}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "decision") == "ASK_CLARIFICATION"
    assert value_at(payload, "reasons") == ["NO_POSITIVE_COATING"]
    assert value_at(payload, "constraints") == None


def test_irrelevant_evidence_never_changes_constraints(inputs):
    amendment = {
        "coatings": [
            {"choices": ["ar"], "negated": False, "span": [1, 2]},
            {"choices": ["bare"], "negated": True, "span": [3, 4]},
            {"choices": ["ar"], "negated": False, "span": [5, 6]},
        ]
    }
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "decision") == "ISSUE_FILTER"
    assert value_at(payload, "constraints.include") == ["ar"]


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "requisition_intent"


def test_schema_identifies_missing_inputs(inputs):
    del inputs["dimensions"]
    with pytest.raises(StageInputError) as problem:
        inspect(inputs)
    assert problem.value.fields[0]["field"] == "dimensions"
    assert "dimensions" in schema()["required"]


def test_stage_observations_are_present_and_stable(inputs):
    stage_record = inspect(inputs)
    assert stage_record["observations"]
    assert stage_record["observations"] == inspect(inputs)["observations"]


def test_stage_never_mutates_the_request(inputs):
    pristine = deepcopy(inputs)
    first = execute(inputs)
    second = execute(inputs)
    assert inputs == pristine
    assert first == second
    assert first is not second
