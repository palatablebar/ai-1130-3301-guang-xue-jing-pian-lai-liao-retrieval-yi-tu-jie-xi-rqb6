from types import MappingProxyType

from .prototype_text import service as prototype_text
from .lens_spans import service as lens_spans
from .coating_dictionary import service as coating_dictionary
from .dimensional_filter import service as dimensional_filter
from .requisition_intent import service as requisition_intent
from .documents import read_scenario
from .receipt import seal


STAGES = MappingProxyType(
    {
        "prototype_text": prototype_text,
        "lens_spans": lens_spans,
        "coating_dictionary": coating_dictionary,
        "dimensional_filter": dimensional_filter,
        "requisition_intent": requisition_intent,
    }
)
CASE_FIELDS = frozenset(
    ["aliases", "allowed_diameters", "maximum_tolerance", "minimum_tolerance", "query"]
)


class WorkflowError(ValueError):
    def __init__(self, code: str, stage: str | None = None, fields: list | None = None):
        self.code = code
        self.stage = stage
        self.fields = fields or []
        super().__init__(code)

    def as_dict(self) -> dict:
        return {"code": self.code, "stage": self.stage, "fields": self.fields}


def known_fields() -> list[str]:
    return sorted(CASE_FIELDS)


def check_envelope(values: dict) -> None:
    issues = [
        {"field": field, "kind": "missing" if field in CASE_FIELDS else "unexpected"}
        for field in sorted(CASE_FIELDS ^ values.keys())
    ]
    if issues:
        raise WorkflowError("INVALID_DOCUMENT", fields=issues)


def allocation_like(values: dict) -> bool:
    """单据带急单批次或现货批次时走库存分配入口。"""
    return "batches" in values or "stock" in values


def dispatch(values: dict) -> dict:
    from .allocation import allocate

    return allocate(values)


def run(values: dict, *, stop_at: str | None = None) -> dict:
    if allocation_like(values):
        if stop_at is not None:
            raise WorkflowError("UNKNOWN_STAGE", stop_at)
        return dispatch(values)
    check_envelope(values)
    if stop_at is not None and stop_at not in STAGES:
        raise WorkflowError("UNKNOWN_STAGE", stop_at)
    current, trail = dict(values), []
    for stage in STAGES:
        step = probe(stage, current)
        trail.append(step)
        current.update(step["data"])
        if stage == stop_at:
            break
    return seal(values, trail, trail[-1]["data"], completed=stage == "requisition_intent")


def probe(name: str, values: dict | None) -> dict:
    module = STAGES.get(name)
    if module is None:
        raise WorkflowError("UNKNOWN_STAGE", name)
    if values is None:
        base = read_scenario("regular")
        for upstream in tuple(STAGES)[: tuple(STAGES).index(name)]:
            base.update(STAGES[upstream].execute(base))
        values = base
    try:
        return module.inspect(values)
    except ValueError as error:
        raise WorkflowError("STAGE_INPUT_REJECTED", name, getattr(error, "fields", [])) from error
