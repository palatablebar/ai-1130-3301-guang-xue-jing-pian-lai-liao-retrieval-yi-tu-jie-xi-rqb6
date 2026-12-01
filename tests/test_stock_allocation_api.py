from copy import deepcopy

import pytest

from fixture_query.allocation import allocate, known_allocation_fields
from fixture_query.stock_allocation.contracts import StageInputError
from fixture_query.workflow import WorkflowError, run

from conftest import value_at


def test_urgent_scenario_is_sealed_and_binds_its_source(client, urgent_case):
    response = client.post("/api/run", json=urgent_case)
    assert response.status_code == 200
    recorded = response.json()
    assert recorded["completed"] is True
    assert recorded["stage_count"] == 1
    assert recorded["stages"][0]["stage"] == "stock_allocation"
    assert recorded["result"]["decision"] == "PARTIAL_ISSUE"
    assert value_at(recorded["result"], "summary.waiting_orders") == 1
    confirm = client.post("/api/verify", json={"receipt": recorded, "source": urgent_case})
    assert confirm.json()["valid"] is True


def test_urgent_scenario_lists_each_claim_and_the_waiting_order(urgent_case):
    result = allocate(urgent_case)["result"]
    rows = {
        row["order_id"]: row
        for batch in result["batches"]
        for row in batch["orders"]
    }
    assert [line["lot_id"] for line in rows["O-101"]["allocations"]] == ["LOT-MIR-254"]
    assert [line["lot_id"] for line in rows["O-102"]["allocations"]] == ["LOT-AR-254"]
    assert rows["O-103"]["status"] == "WAITING"
    assert rows["O-103"]["reason"] == "INSUFFICIENT_STOCK"
    assert rows["O-104"]["status"] == "ISSUED"


def test_urgent_demo_agrees_with_a_full_run(client, urgent_case):
    demo = client.get("/api/demo/urgent").json()
    response = client.post("/api/run", json=urgent_case).json()
    assert demo["result"] == response["result"]
    assert demo["receipt_sha256"] == response["receipt_sha256"]


def test_urgent_scenario_is_reachable_through_the_scenario_endpoint(client):
    case_response = client.get("/api/scenarios/urgent")
    assert case_response.status_code == 200
    assert case_response.json()["case"] == "urgent"


def test_stock_allocation_stage_route_matches_the_full_run(client, urgent_case):
    inspection = client.post("/api/stock_allocation/inspect", json={})
    assert inspection.status_code == 200
    full = client.post("/api/run", json=urgent_case).json()
    assert inspection.json() == full["stages"][0]
    schema = client.get("/api/stock_allocation/schema").json()
    assert schema["stage"] == "stock_allocation"
    assert set(schema["required"]) == {
        "batches",
        "stock",
        "aliases",
        "allowed_diameters",
        "minimum_tolerance",
        "maximum_tolerance",
    }


def test_retry_with_the_echoed_ledger_keeps_the_same_claim(urgent_case):
    first = allocate(urgent_case)["result"]
    replay = allocate({**urgent_case, "ledger": first["ledger"]})["result"]
    assert replay["batches"] == first["batches"]
    assert replay["ledger"] == first["ledger"]
    assert replay["stock"] == first["stock"]


def test_later_batches_cannot_take_stock_already_claimed(urgent_case):
    first = allocate(urgent_case)["result"]
    extra = {
        "batch_id": "B-003",
        "orders": [{"order_id": "O-105", "quantity": 1, "query": "找直径 25.4mm ±0.1mm AR"}],
    }
    later = allocate(
        {**urgent_case, "batches": urgent_case["batches"] + [extra], "ledger": first["ledger"]}
    )["result"]
    row = later["batches"][-1]["orders"][0]
    assert row["status"] == "WAITING"
    assert row["reason"] == "INSUFFICIENT_STOCK"


def test_replaying_a_batch_does_not_double_claim(urgent_case):
    first = allocate(urgent_case)["result"]
    single = deepcopy(urgent_case)
    single["batches"] = [urgent_case["batches"][0]]
    first_batch = allocate(single)["result"]
    replay = allocate(
        {**single, "ledger": [entry for entry in first["ledger"] if entry["batch_id"] == "B-001"]}
    )["result"]
    assert replay["batches"] == first_batch["batches"]
    for lot in replay["stock"]:
        assert lot["allocated"] <= lot["quantity"]


def test_duplicate_order_ids_are_rejected_before_allocation(urgent_case):
    duplicated = deepcopy(urgent_case)
    duplicated["batches"][1]["orders"][0]["order_id"] = "O-101"
    with pytest.raises(WorkflowError) as problem:
        allocate(duplicated)
    assert problem.value.code == "STAGE_INPUT_REJECTED"
    assert problem.value.stage == "stock_allocation"


def test_missing_envelope_field_is_a_machine_readable_error(client, urgent_case):
    del urgent_case["stock"]
    response = client.post("/api/run", json=urgent_case)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_DOCUMENT"
    assert response.json()["detail"]["fields"] == [{"field": "stock", "kind": "missing"}]


def test_unknown_field_is_rejected_at_the_envelope(client, urgent_case):
    urgent_case["decision"] = "signed-off"
    response = client.post("/api/run", json=urgent_case)
    assert response.status_code == 422
    assert response.json()["detail"]["fields"] == [
        {"field": "decision", "kind": "unexpected"}
    ]


def test_stop_at_is_not_supported_for_allocation_documents(client, urgent_case):
    response = client.post("/api/run", json=urgent_case, params={"stop_at": "prototype_text"})
    assert response.status_code == 404
    assert response.json()["detail"]["stage"] == "prototype_text"


def test_allocation_envelope_matches_known_fields(urgent_case):
    assert set(urgent_case) <= set(known_allocation_fields())
    assert {"batches", "stock"} <= set(urgent_case)


def test_run_recognizes_allocation_documents(urgent_case):
    report = run(urgent_case)
    assert report["result"]["decision"] == "PARTIAL_ISSUE"
