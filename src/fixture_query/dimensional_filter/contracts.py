from collections.abc import Mapping
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    JsonValue,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)


from typing_extensions import NotRequired, TypedDict


POLICY = "按 Decimal 核对公差端点与目录标称直径，双解都保留供补问。"
STAGE = "dimensional_filter"


class MeasuresRow(TypedDict):
    end: StrictInt
    kind: StrictStr
    mm: float
    start: StrictInt
    token: StrictStr


class DimensionalFilter(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    measures: list[MeasuresRow]
    allowed_diameters: JsonValue
    minimum_tolerance: float
    maximum_tolerance: float

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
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


def decode(values: Mapping) -> DimensionalFilter:
    try:
        return DimensionalFilter.model_validate(values)
    except ValidationError as error:
        issues = []
        for failure in error.errors(include_input=False, include_context=False, include_url=False):
            key = ".".join(str(piece) for piece in failure["loc"])
            issues.append({"field": key, "kind": failure["type"]})
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = DimensionalFilter.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
