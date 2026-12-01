from collections import defaultdict
from decimal import Decimal

from .contracts import StockAllocation
from ..workflow import WorkflowError, run as run_search


def _search_document(request: StockAllocation, order) -> dict:
    """把急单的检索原话和共享策略交给既有五阶段检索入口。"""
    return {
        "query": order.query,
        "aliases": request.aliases,
        "allowed_diameters": request.allowed_diameters,
        "minimum_tolerance": request.minimum_tolerance,
        "maximum_tolerance": request.maximum_tolerance,
    }


def search(request: StockAllocation, order) -> dict:
    """单张急单沿用检索入口给出的直径与镀膜约束。"""
    try:
        report = run_search(_search_document(request, order))
    except (WorkflowError, TypeError, ValueError):
        return {
            "decision": "ASK_CLARIFICATION",
            "constraints": None,
            "reasons": ["QUERY_INPUT_REJECTED"],
            "questions": ["请核对检索原话与规格"],
        }
    result = report["result"]
    return {
        "decision": result["decision"],
        "constraints": result["constraints"],
        "reasons": result["reasons"],
        "questions": result["handoff"]["questions"],
    }


def _eligible_lot_ids(search_result: dict, lots) -> list[str]:
    """直径与镀膜条件都满足的现货批次；不满足的批次一律不参与分配。"""
    constraints = search_result["constraints"]
    if constraints is None:
        return []
    diameters = {Decimal(str(value)) for value in constraints["diameter_mm"]}
    included = set(constraints["include"])
    excluded = set(constraints["exclude"])
    return [
        lot.lot_id
        for lot in lots
        if lot.surface in included
        and lot.surface not in excluded
        and Decimal(str(lot.nominal_diameter_mm)) in diameters
    ]


def _allocation_line(lot_id: str, quantity: int, lots_by_id: dict) -> dict:
    lot = lots_by_id.get(lot_id)
    return {
        "lot_id": lot_id,
        "surface": lot.surface if lot else None,
        "nominal_diameter_mm": lot.nominal_diameter_mm if lot else None,
        "quantity": quantity,
    }


def _ledger_order(order_id, quantity, query, status, reason, shortfall, questions, allocations) -> dict:
    return {
        "order_id": order_id,
        "quantity": quantity,
        "query": query,
        "status": status,
        "reason": reason,
        "shortfall": shortfall,
        "questions": list(questions),
        "allocations": allocations,
    }


def calculate(request: StockAllocation) -> dict:
    lots = request.stock
    lots_by_id = {lot.lot_id: lot for lot in lots}
    on_hand = {lot.lot_id: lot.quantity for lot in lots}

    # 台账是之前已签发的结果。它代表的货已经出库，先从库存快照里扣除，
    # 这样重试同一批急单不会再次占用，后交的急单也拿不到已经被占用的货。
    ledger_by_batch = {entry.batch_id: entry for entry in request.ledger}
    committed = defaultdict(int)
    for entry in request.ledger:
        for record in entry.orders:
            for line in record.allocations:
                committed[line.lot_id] += line.quantity
    warnings = []
    unknown = sorted({lot_id for lot_id in committed if lot_id not in on_hand})
    if unknown:
        raise ValueError("台账占用引用了库存快照中不存在的批次：" + "、".join(unknown))
    for lot_id, used in committed.items():
        if used > on_hand[lot_id]:
            raise ValueError(f"台账占用超过库存快照：{lot_id}")
    available = {
        lot.lot_id: max(0, lot.quantity - committed.get(lot.lot_id, 0)) for lot in lots
    }

    for batch in request.batches:
        entry = ledger_by_batch.get(batch.batch_id)
        if entry is None:
            continue
        records = {record.order_id: record for record in entry.orders}
        if set(records) != {order.order_id for order in batch.orders}:
            raise ValueError(f"重试批次 {batch.batch_id} 的急单编号与台账不一致")
        for order in batch.orders:
            if records[order.order_id].quantity != order.quantity:
                raise ValueError(
                    f"重试批次 {batch.batch_id} 的急单 {order.order_id} 数量与台账不一致"
                )

    plans = []
    for batch_index, batch in enumerate(request.batches):
        entry = ledger_by_batch.get(batch.batch_id)
        records = {record.order_id: record for record in entry.orders} if entry else {}
        for order_index, order in enumerate(batch.orders):
            info = search(request, order)
            plans.append(
                {
                    "batch_index": batch_index,
                    "order_index": order_index,
                    "batch_id": batch.batch_id,
                    "order": order,
                    "search": info,
                    "record": records.get(order.order_id),
                    "eligible": _eligible_lot_ids(info, lots),
                }
            )

    # 有替代现货的急单不该先拿走紧缺件。只能用在少数批次上的急单排在前面，
    # 挑货时先拿其他急单也能用到的批次，把自己专用的现货留给必要的时候。
    initial_available = dict(available)
    fresh = [
        plan
        for plan in plans
        if plan["record"] is None and plan["search"]["decision"] == "ISSUE_FILTER"
    ]
    contenders = defaultdict(list)
    for plan in fresh:
        for lot_id in plan["eligible"]:
            contenders[lot_id].append(plan)

    def priority(plan):
        usable = [lot_id for lot_id in plan["eligible"] if initial_available[lot_id] > 0]
        constraints = plan["search"]["constraints"] or {}
        # 接受的镀膜和直径越单一，越没有替代货，越要先分到紧缺件。
        alternatives = len(constraints.get("include", [])) * len(
            constraints.get("diameter_mm", [])
        )
        return (
            alternatives,
            len(usable),
            sum(initial_available[lot_id] for lot_id in usable),
            plan["batch_index"],
            plan["order_index"],
        )

    allocated_report = defaultdict(int, committed)
    for plan in sorted(fresh, key=priority):
        order = plan["order"]
        candidates = [lot_id for lot_id in plan["eligible"] if available[lot_id] > 0]
        total_available = sum(available[lot_id] for lot_id in candidates)
        if total_available < order.quantity:
            plan["status"] = "WAITING"
            plan["reason"] = "NO_ELIGIBLE_STOCK" if not plan["eligible"] else "INSUFFICIENT_STOCK"
            plan["shortfall"] = order.quantity - total_available
            plan["allocations"] = []
            continue
        # 先拿其他急单也能用到的批次，把只有自己能用的现货留作后备。
        ranked = sorted(
            candidates,
            key=lambda lot_id: (-len(contenders[lot_id]), -available[lot_id], lot_id),
        )
        need = order.quantity
        lines = []
        for lot_id in ranked:
            take = min(available[lot_id], need)
            if take <= 0:
                continue
            available[lot_id] -= take
            need -= take
            allocated_report[lot_id] += take
            lines.append(_allocation_line(lot_id, take, lots_by_id))
            if need == 0:
                break
        plan["status"] = "ISSUED"
        plan["reason"] = None
        plan["shortfall"] = None
        plan["allocations"] = lines

    for plan in plans:
        record = plan["record"]
        if record is not None:
            status = record.status
            if status is None:
                if record.allocations:
                    status = "ISSUED"
                elif plan["search"]["decision"] != "ISSUE_FILTER":
                    status = "NEEDS_CLARIFICATION"
                else:
                    status = "WAITING"
            reason = record.reason
            if status == "NEEDS_CLARIFICATION" and reason is None:
                reason = (
                    plan["search"]["reasons"][0]
                    if plan["search"]["reasons"]
                    else "SEARCH_CLARIFICATION"
                )
            shortfall = record.shortfall
            if status == "WAITING" and shortfall is None:
                shortfall = plan["order"].quantity - sum(
                    available[lot_id] for lot_id in plan["eligible"]
                )
            plan["status"] = status
            plan["reason"] = reason
            plan["shortfall"] = shortfall
            plan["allocations"] = [
                _allocation_line(line.lot_id, line.quantity, lots_by_id)
                for line in record.allocations
            ]
        elif plan["search"]["decision"] != "ISSUE_FILTER":
            plan["status"] = "NEEDS_CLARIFICATION"
            plan["reason"] = (
                plan["search"]["reasons"][0] if plan["search"]["reasons"] else "SEARCH_CLARIFICATION"
            )
            plan["shortfall"] = None
            plan["allocations"] = []
        plan["questions"] = (
            list(record.questions)
            if record is not None and record.questions
            else plan["search"]["questions"]
        )

    batches_out = []
    orders_out = []
    for batch_index, batch in enumerate(request.batches):
        rows = []
        for plan in plans:
            if plan["batch_index"] != batch_index:
                continue
            order = plan["order"]
            row = {
                "order_id": order.order_id,
                "query": order.query,
                "quantity": order.quantity,
                "status": plan["status"],
                "reason": plan["reason"],
                "shortfall": plan["shortfall"],
                "allocations": plan["allocations"],
                "questions": plan["questions"],
                "search": plan["search"],
            }
            rows.append(row)
            orders_out.append(row)
        batches_out.append({"batch_id": batch.batch_id, "orders": rows})

    issued = [row for row in orders_out if row["status"] == "ISSUED"]
    waiting = [row for row in orders_out if row["status"] == "WAITING"]
    clarifying = [row for row in orders_out if row["status"] == "NEEDS_CLARIFICATION"]
    if issued and not waiting and not clarifying:
        decision = "ISSUE_ALLOCATION"
    elif issued:
        decision = "PARTIAL_ISSUE"
    elif waiting:
        decision = "WAIT_FOR_STOCK"
    else:
        decision = "ASK_CLARIFICATION"

    # 重试时同批条目整段替换，其余旧批次依次回放；新提交的批次追加在后面，
    # 新旧台账不会重复记录同一张急单。
    replayed = {batch["batch_id"] for batch in batches_out}
    ledger_next = [
        {
            "batch_id": entry.batch_id,
            "orders": [
                _ledger_order(
                    record.order_id,
                    record.quantity,
                    record.query,
                    record.status,
                    record.reason,
                    record.shortfall,
                    record.questions,
                    [
                        {"lot_id": line.lot_id, "quantity": line.quantity}
                        for line in record.allocations
                    ],
                )
                for record in entry.orders
            ],
        }
        for entry in request.ledger
        if entry.batch_id not in replayed
    ]
    ledger_next.extend(
        {
            "batch_id": batch["batch_id"],
            "orders": [
                _ledger_order(
                    row["order_id"],
                    row["quantity"],
                    row["query"],
                    row["status"],
                    row["reason"],
                    row["shortfall"],
                    row["questions"],
                    [
                        {"lot_id": line["lot_id"], "quantity": line["quantity"]}
                        for line in row["allocations"]
                    ],
                )
                for row in batch["orders"]
            ],
        }
        for batch in batches_out
    )

    return {
        "decision": decision,
        "batches": batches_out,
        "stock": [
            {
                "lot_id": lot.lot_id,
                "surface": lot.surface,
                "nominal_diameter_mm": lot.nominal_diameter_mm,
                "quantity": lot.quantity,
                "allocated": allocated_report.get(lot.lot_id, 0),
                "remaining": available[lot.lot_id],
            }
            for lot in lots
        ],
        "summary": {
            "batches": len(request.batches),
            "orders": len(orders_out),
            "issued_orders": len(issued),
            "waiting_orders": len(waiting),
            "clarifying_orders": len(clarifying),
            "allocated_units": sum(
                line["quantity"] for row in orders_out for line in row["allocations"]
            ),
            "carried_over_units": sum(committed.values()),
        },
        "ledger": ledger_next,
        "warnings": warnings,
    }


def review(request: StockAllocation, output: dict) -> dict:
    on_hand = {lot.lot_id: lot.quantity for lot in request.stock}
    diameters = {
        lot.lot_id: Decimal(str(lot.nominal_diameter_mm)) for lot in request.stock
    }
    surfaces = {lot.lot_id: lot.surface for lot in request.stock}
    for batch in output["batches"]:
        for row in batch["orders"]:
            taken = sum(line["quantity"] for line in row["allocations"])
            if row["status"] == "ISSUED" and taken != row["quantity"]:
                raise ValueError("stock_allocation 结果无法与业务输入对账")
            if row["status"] != "ISSUED" and row["allocations"]:
                raise ValueError("stock_allocation 结果无法与业务输入对账")
            for line in row["allocations"]:
                constraints = row["search"]["constraints"]
                if constraints is None:
                    raise ValueError("stock_allocation 结果无法与业务输入对账")
                if surfaces.get(line["lot_id"]) not in constraints["include"]:
                    raise ValueError("stock_allocation 结果无法与业务输入对账")
                if surfaces.get(line["lot_id"]) in constraints["exclude"]:
                    raise ValueError("stock_allocation 结果无法与业务输入对账")
                if diameters.get(line["lot_id"]) not in {
                    Decimal(str(value)) for value in constraints["diameter_mm"]
                }:
                    raise ValueError("stock_allocation 结果无法与业务输入对账")
    for lot in output["stock"]:
        if lot["allocated"] > on_hand[lot["lot_id"]] or lot["remaining"] < 0:
            raise ValueError("stock_allocation 结果无法与业务输入对账")
        if lot["allocated"] + lot["remaining"] != on_hand[lot["lot_id"]]:
            raise ValueError("stock_allocation 结果无法与业务输入对账")
    ledger_ids = [order["order_id"] for entry in output["ledger"] for order in entry["orders"]]
    if len(set(ledger_ids)) != len(ledger_ids):
        raise ValueError("stock_allocation 结果无法与业务输入对账")
    for entry in output["ledger"]:
        for order in entry["orders"]:
            taken = sum(line["quantity"] for line in order["allocations"])
            if order["status"] == "ISSUED" and taken != order["quantity"]:
                raise ValueError("stock_allocation 结果无法与业务输入对账")
            if order["status"] != "ISSUED" and order["allocations"]:
                raise ValueError("stock_allocation 结果无法与业务输入对账")
    return {
        "pending_batches": len(request.batches),
        "allocated_lots": sum(row["allocated"] > 0 for row in output["stock"]),
        "allocated_units": output["summary"]["allocated_units"],
        "waiting_orders": output["summary"]["waiting_orders"],
    }
