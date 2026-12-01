from copy import deepcopy

import pytest
from fixture_query.prototype_text.service import execute, inspect, schema
from fixture_query.prototype_text.contracts import StageInputError


from conftest import value_at


BASE_INPUT = {"query": "找 Φ２５．４mm ±０．１mm AR，排除裸片"}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def test_prototype_text_reference(inputs):
    payload = execute(inputs)
    assert value_at(payload, "normalized") == "找 φ25.4mm ±0.1mm ar,排除裸片"
    assert value_at(payload, "offsets.3") == [3, 4]


def test_combining_characters_preserve_original_offsets(inputs):
    amendment = {"query": "  Å\u3000ß 😀 "}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "normalized") == "å ss 😀"
    assert value_at(payload, "offsets") == [[2, 4], [4, 5], [5, 6], [5, 6], [6, 7], [7, 8]]


def test_whitespace_has_no_phantom_tokens(inputs):
    amendment = {"query": "\u3000 \t"}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "normalized") == ""
    assert value_at(payload, "offsets") == []


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "prototype_text"


def test_schema_identifies_missing_inputs(inputs):
    del inputs["query"]
    with pytest.raises(StageInputError) as problem:
        inspect(inputs)
    assert problem.value.fields[0]["field"] == "query"
    assert "query" in schema()["required"]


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
