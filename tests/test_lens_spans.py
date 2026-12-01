from copy import deepcopy

import pytest
from fixture_query.lens_spans.service import execute, inspect, schema
from fixture_query.lens_spans.contracts import StageInputError


from conftest import value_at


BASE_INPUT = {
    "normalized": "找 φ25.4mm ±0.1mm ar,排除裸片",
    "offsets": [
        [0, 1],
        [1, 2],
        [2, 3],
        [3, 4],
        [4, 5],
        [5, 6],
        [6, 7],
        [7, 8],
        [8, 9],
        [9, 10],
        [10, 11],
        [11, 12],
        [12, 13],
        [13, 14],
        [14, 15],
        [15, 16],
        [16, 17],
        [17, 18],
        [18, 19],
        [19, 20],
        [20, 21],
        [21, 22],
        [22, 23],
        [23, 24],
    ],
}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def test_lens_spans_reference(inputs):
    payload = execute(inputs)
    assert value_at(payload, "measures.0.mm") == 25.4
    assert value_at(payload, "measures.1.kind") == "tolerance"
    assert value_at(payload, "measures.1.mm") == 0.1


def test_tolerance_is_never_a_second_diameter(inputs):
    amendment = {
        "normalized": "1cm +/- 20um",
        "offsets": [
            [0, 1],
            [1, 2],
            [2, 3],
            [3, 4],
            [4, 5],
            [5, 6],
            [6, 7],
            [7, 8],
            [8, 9],
            [9, 10],
            [10, 11],
            [11, 12],
        ],
    }
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "measures.0.mm") == 10.0
    assert value_at(payload, "measures.1.mm") == 0.02
    assert value_at(payload, "measures.1.kind") == "tolerance"


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "lens_spans"


def test_schema_identifies_missing_inputs(inputs):
    del inputs["normalized"]
    with pytest.raises(StageInputError) as problem:
        inspect(inputs)
    assert problem.value.fields[0]["field"] == "normalized"
    assert "normalized" in schema()["required"]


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
