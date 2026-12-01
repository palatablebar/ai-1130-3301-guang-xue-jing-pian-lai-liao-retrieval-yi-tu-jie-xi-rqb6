from copy import deepcopy

import pytest
from fixture_query.dimensional_filter.service import execute, inspect, schema
from fixture_query.dimensional_filter.contracts import StageInputError


from conftest import value_at


BASE_INPUT = {
    "measures": [
        {"kind": "diameter", "mm": 25.4, "start": 3, "end": 9, "token": "25.4mm"},
        {"kind": "tolerance", "mm": 0.1, "start": 10, "end": 16, "token": "±0.1mm"},
    ],
    "allowed_diameters": [25.4, 30, 50.8],
    "minimum_tolerance": 0.02,
    "maximum_tolerance": 0.25,
}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def test_dimensional_filter_reference(inputs):
    payload = execute(inputs)
    assert value_at(payload, "dimensions.status") == "READY"
    assert value_at(payload, "dimensions.eligible") == [25.4]


def test_decimal_tolerance_edges_are_inclusive(inputs):
    amendment = {"allowed_diameters": [25.3, 25.5, 25.51]}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "dimensions.eligible") == [25.3, 25.5]


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "dimensional_filter"


def test_schema_identifies_missing_inputs(inputs):
    del inputs["measures"]
    with pytest.raises(StageInputError) as problem:
        inspect(inputs)
    assert problem.value.fields[0]["field"] == "measures"
    assert "measures" in schema()["required"]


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
