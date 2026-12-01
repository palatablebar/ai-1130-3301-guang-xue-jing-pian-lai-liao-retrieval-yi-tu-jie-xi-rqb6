"""急单库存分配的签发入口。

与检索意图的五个阶段不同，一张单据承载多张急单、现货批次和既有台账，
因此使用独立的信封校验和单阶段收据。每张急单的检索仍调用既有五阶段入口。
"""
from .documents import read_scenario
from .receipt import seal
from .stock_allocation import service as stock_allocation
from .stock_allocation.contracts import STAGE
from .workflow import WorkflowError


ALLOCATION_FIELDS = frozenset(
    [
        "allowed_diameters",
        "aliases",
        "batches",
        "maximum_tolerance",
        "minimum_tolerance",
        "stock",
    ]
)
OPTIONAL_FIELDS = frozenset(["ledger"])


def known_allocation_fields() -> list[str]:
    return sorted(ALLOCATION_FIELDS | OPTIONAL_FIELDS)


def check_allocation_envelope(values: dict) -> None:
    issues = [
        {"field": field, "kind": "missing"}
        for field in sorted(ALLOCATION_FIELDS - values.keys())
    ]
    issues.extend(
        {"field": field, "kind": "unexpected"}
        for field in sorted(values.keys() - ALLOCATION_FIELDS - OPTIONAL_FIELDS)
    )
    if issues:
        raise WorkflowError("INVALID_DOCUMENT", fields=issues)


def _inspect(values: dict) -> dict:
    try:
        return stock_allocation.inspect(values)
    except WorkflowError:
        raise
    except ValueError as error:
        raise WorkflowError(
            "STAGE_INPUT_REJECTED", STAGE, getattr(error, "fields", [])
        ) from error


def allocate(values: dict) -> dict:
    """签发一批急单的库存分配，并按统一收据格式封印。"""
    check_allocation_envelope(values)
    step = _inspect(values)
    return seal(values, [step], step["data"], completed=True)


def inspect_allocation(values: dict | None) -> dict:
    if values is None:
        values = read_scenario("urgent")
    return _inspect(values)
