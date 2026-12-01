from copy import deepcopy

import pytest
from fixture_query.stock_allocation.contracts import StageInputError
from fixture_query.stock_allocation.service import execute, inspect, schema


from conftest import value_at


POLICY = {
    "aliases": {"ar": ["AR", "增透"], "bare": ["裸片", "无膜"], "mirror": ["反射"]},
    "allowed_diameters": [25.4, 30, 50.8],
    "minimum_tolerance": 0.02,
    "maximum_tolerance": 0.25,
}


def order(order_id, quantity, query="找直径 25.4mm ±0.1mm AR"):
    return {"order_id": order_id, "quantity": quantity, "query": query}


def lot(lot_id, diameter, surface, quantity):
    return {
        "lot_id": lot_id,
        "nominal_diameter_mm": diameter,
        "surface": surface,
        "quantity": quantity,
    }


BASE_INPUT = {
    **POLICY,
    "batches": [{"batch_id": "B-1", "orders": [order("O-1", 2)]}],
    "stock": [lot("L-AR", 25.4, "ar", 5), lot("L-BARE", 25.4, "bare", 5)],
}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def orders_of(payload, batch_index=0):
    return value_at(payload, f"batches.{batch_index}.orders")


def test_reference_allocation_claims_matching_stock(inputs):
    payload = execute(inputs)
    assert payload["decision"] == "ISSUE_ALLOCATION"
    row = orders_of(payload)[0]
    assert row["status"] == "ISSUED"
    assert [(line["lot_id"], line["quantity"]) for line in row["allocations"]] == [
        ("L-AR", 2)
    ]
    assert value_at(payload, "stock.0.remaining") == 3
    assert value_at(payload, "stock.1.allocated") == 0


def test_diameter_and_coating_must_both_match(inputs):
    # 裸片被排除，直径不对的 AR 也不可分。
    inputs["stock"] = [lot("L-BARE", 25.4, "bare", 9), lot("L-AR-508", 50.8, "ar", 9)]
    payload = execute(inputs)
    row = orders_of(payload)[0]
    assert row["status"] == "WAITING"
    assert row["reason"] == "NO_ELIGIBLE_STOCK"
    assert row["shortfall"] == 2
    assert value_at(payload, "stock.0.allocated") == 0
    assert value_at(payload, "stock.1.allocated") == 0


def test_two_batches_never_overdraw_shared_stock(inputs):
    inputs["batches"] = [
        {"batch_id": "B-1", "orders": [order("O-1", 4)]},
        {"batch_id": "B-2", "orders": [order("O-2", 4)]},
    ]
    inputs["stock"] = [lot("L-AR", 25.4, "ar", 5)]
    payload = execute(inputs)
    first, second = orders_of(payload, 0)[0], orders_of(payload, 1)[0]
    assert first["status"] == "ISSUED"
    assert first["allocations"][0]["quantity"] == 4
    assert second["status"] == "WAITING"
    assert second["shortfall"] == 3
    assert value_at(payload, "stock.0.allocated") == 4
    assert value_at(payload, "stock.0.remaining") == 1


def test_order_with_alternative_leaves_scarce_lot_to_single_source_order(inputs):
    # O-FLEX 用 AR 或反射都行，O-ONLY 只能用反射。O-FLEX 应先拿 AR，留给 O-ONLY 反射。
    inputs["batches"] = [
        {
            "batch_id": "B-1",
            "orders": [
                order("O-FLEX", 1, "找直径 25.4mm ±0.1mm AR 或 反射"),
                order("O-ONLY", 1, "找直径 25.4mm ±0.1mm 反射"),
            ],
        }
    ]
    inputs["stock"] = [lot("L-AR", 25.4, "ar", 1), lot("L-MIR", 25.4, "mirror", 1)]
    payload = execute(inputs)
    flex, only = orders_of(payload)
    assert (flex["status"], only["status"]) == ("ISSUED", "ISSUED")
    assert [line["lot_id"] for line in flex["allocations"]] == ["L-AR"]
    assert [line["lot_id"] for line in only["allocations"]] == ["L-MIR"]


def test_single_source_order_is_served_before_alternative_order(inputs):
    # 只有一款反射现货；先用反射的单应在有替代货的单之前拿到它。
    inputs["batches"] = [
        {
            "batch_id": "B-1",
            "orders": [
                order("O-FLEX", 1, "找直径 25.4mm ±0.1mm AR 或 反射"),
                order("O-ONLY", 1, "找直径 25.4mm ±0.1mm 反射"),
            ],
        }
    ]
    inputs["stock"] = [lot("L-MIR", 25.4, "mirror", 1)]
    payload = execute(inputs)
    flex, only = orders_of(payload)
    assert (flex["status"], only["status"]) == ("WAITING", "ISSUED")
    assert only["allocations"][0]["lot_id"] == "L-MIR"


def test_clarification_never_claims_stock(inputs):
    inputs["batches"] = [{"batch_id": "B-1", "orders": [order("O-1", 2, "直径 25.4mm AR")]}]
    payload = execute(inputs)
    row = orders_of(payload)[0]
    assert row["status"] == "NEEDS_CLARIFICATION"
    assert row["allocations"] == []
    assert value_at(payload, "stock.0.allocated") == 0


def test_partial_order_is_not_split_below_requested_quantity(inputs):
    inputs["stock"] = [lot("L-AR", 25.4, "ar", 1)]
    payload = execute(inputs)
    row = orders_of(payload)[0]
    assert row["status"] == "WAITING"
    assert row["shortfall"] == 1
    assert value_at(payload, "stock.0.allocated") == 0


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "stock_allocation"


def test_schema_identifies_missing_inputs(inputs):
    del inputs["stock"]
    with pytest.raises(StageInputError) as problem:
        inspect(inputs)
    assert problem.value.fields[0]["field"] == "stock"
    assert "stock" in schema()["required"]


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


def test_ledger_echo_is_ready_to_replay(inputs):
    first = execute(inputs)
    replay = execute({**inputs, "ledger": first["ledger"]})
    assert replay["batches"] == first["batches"]
    assert replay["ledger"] == first["ledger"]
    assert replay["summary"]["carried_over_units"] == 2
