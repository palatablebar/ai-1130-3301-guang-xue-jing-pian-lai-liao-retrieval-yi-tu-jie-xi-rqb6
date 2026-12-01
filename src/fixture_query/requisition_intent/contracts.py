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


POLICY = "保留可审计的纳入与排除条件，出现冲突、缺参或镀膜歧义时生成补问而非宽搜。"
STAGE = "requisition_intent"


class CoatingsRow(TypedDict):
    choices: list[JsonValue]
    negated: StrictBool
    span: list[JsonValue]


class RequisitionIntent(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    dimensions: dict[str, JsonValue]
    coatings: list[CoatingsRow]

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if self.dimensions.get("status") == "READY" and not self.dimensions.get("eligible"):
            raise ValueError("可走采购的直径集合不可为空")
        if any(not hit["choices"] for hit in self.coatings):
            raise ValueError("每一处镀膜匹配必须带候选类别")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        self.stage = STAGE
        self.fields = fields
        super().__init__(f"{STAGE} 输入无效：" + "、".join(field["field"] for field in fields))


def decode(values: Mapping) -> RequisitionIntent:
    try:
        return RequisitionIntent.model_validate(values)
    except ValidationError as error:
        issues = []
        for failure in error.errors(include_input=False, include_context=False, include_url=False):
            key = ".".join(str(piece) for piece in failure["loc"])
            issues.append({"field": key, "kind": failure["type"]})
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = RequisitionIntent.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
