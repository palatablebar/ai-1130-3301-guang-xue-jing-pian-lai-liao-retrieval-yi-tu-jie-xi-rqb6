from collections.abc import Mapping
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)

POLICY = "按检索约束匹配现货批次，先满足只能用紧缺货的急单，共用库存不超领，同批重试不重复占用。"
STAGE = "stock_allocation"
# 检索入口沿用既有五阶段单据的共享策略字段。
SEARCH_FIELDS = (
    "aliases",
    "allowed_diameters",
    "maximum_tolerance",
    "minimum_tolerance",
)


class Order(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    order_id: StrictStr
    quantity: StrictInt = Field(ge=1)
    query: StrictStr

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if not self.order_id.strip():
            raise ValueError("急单编号不能为空")
        return self


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    batch_id: StrictStr
    orders: list[Order] = Field(min_length=1)

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if not self.batch_id.strip():
            raise ValueError("急单批次编号不能为空")
        if len({order.order_id for order in self.orders}) != len(self.orders):
            raise ValueError("同一批次内急单编号重复")
        return self


class StockLot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    lot_id: StrictStr
    nominal_diameter_mm: float = Field(gt=0)
    surface: StrictStr
    quantity: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if not self.lot_id.strip():
            raise ValueError("库存批次编号不能为空")
        if not self.surface.strip():
            raise ValueError("库存镀膜类别不能为空")
        return self


class AllocationLine(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    lot_id: StrictStr
    quantity: StrictInt = Field(ge=1)


class LedgerOrder(BaseModel):
    """上一轮已落定的单据明细；重试时据此原样回放，不再二次占库。"""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    order_id: StrictStr
    quantity: StrictInt = Field(ge=1)
    query: StrictStr | None = None
    allocations: list[AllocationLine] = Field(default_factory=list)
    status: StrictStr | None = None
    reason: StrictStr | None = None
    shortfall: StrictInt | None = None
    questions: list[StrictStr] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if self.status not in (None, "ISSUED", "WAITING", "NEEDS_CLARIFICATION"):
            raise ValueError(f"台账急单 {self.order_id} 的状态无效")
        taken = sum(line.quantity for line in self.allocations)
        if self.status in (None, "ISSUED") and self.allocations and taken != self.quantity:
            raise ValueError(f"台账急单 {self.order_id} 的占用数量与急单数量不一致")
        if self.status in ("WAITING", "NEEDS_CLARIFICATION") and self.allocations:
            raise ValueError(f"台账急单 {self.order_id} 未签发却占用了批次")
        if len({line.lot_id for line in self.allocations}) != len(self.allocations):
            raise ValueError(f"台账急单 {self.order_id} 对同一批次重复占用")
        return self


class LedgerEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    batch_id: StrictStr
    orders: list[LedgerOrder] = Field(min_length=1)

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if len({order.order_id for order in self.orders}) != len(self.orders):
            raise ValueError("台账内急单编号重复")
        return self


class StockAllocation(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    batches: list[Batch] = Field(min_length=1)
    stock: list[StockLot] = Field(min_length=1)
    aliases: dict[str, JsonValue]
    allowed_diameters: JsonValue
    minimum_tolerance: float
    maximum_tolerance: float
    ledger: list[LedgerEntry] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if len({batch.batch_id for batch in self.batches}) != len(self.batches):
            raise ValueError("急单批次编号重复")
        if len({lot.lot_id for lot in self.stock}) != len(self.stock):
            raise ValueError("库存批次编号重复")
        current = [order.order_id for batch in self.batches for order in batch.orders]
        if len(set(current)) != len(current):
            raise ValueError("急单编号重复")
        if len({entry.batch_id for entry in self.ledger}) != len(self.ledger):
            raise ValueError("台账批次编号重复")
        ledger_orders = [order.order_id for entry in self.ledger for order in entry.orders]
        if len(set(ledger_orders)) != len(ledger_orders):
            raise ValueError("台账内急单编号重复")
        # 重试同一批急单时该批会同时出现在批次和台账里；其余重叠视为重复占用。
        replay_batches = {entry.batch_id for entry in self.ledger}
        ledger_by_batch = {entry.batch_id: entry for entry in self.ledger}
        for batch in self.batches:
            if batch.batch_id in replay_batches:
                recorded = {order.order_id for order in ledger_by_batch[batch.batch_id].orders}
                if recorded != {order.order_id for order in batch.orders}:
                    raise ValueError(f"重试批次 {batch.batch_id} 的急单编号与台账不一致")
            else:
                overlap = {order.order_id for order in batch.orders} & set(ledger_orders)
                if overlap:
                    raise ValueError(
                        "台账已记录的急单不能作为新急单提交：" + "、".join(sorted(overlap))
                    )
        if any(
            not label.strip() or not isinstance(words, list)
            for label, words in self.aliases.items()
        ):
            raise ValueError("镀膜词表须包含标签及别名数组")
        if not isinstance(self.allowed_diameters, list) or any(
            type(item) not in (int, float) or item <= 0 for item in self.allowed_diameters
        ):
            raise ValueError("目录标称直径须为正数")
        if self.maximum_tolerance < self.minimum_tolerance:
            raise ValueError("最大公差不能小于最小公差")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        self.stage = STAGE
        self.fields = fields
        super().__init__(f"{STAGE} 输入无效：" + "、".join(field["field"] for field in fields))


def decode(values: Mapping) -> StockAllocation:
    try:
        return StockAllocation.model_validate(values)
    except ValidationError as error:
        issues = []
        for failure in error.errors(include_input=False, include_context=False, include_url=False):
            key = ".".join(str(piece) for piece in failure["loc"])
            issues.append({"field": key, "kind": failure["type"]})
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = StockAllocation.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
