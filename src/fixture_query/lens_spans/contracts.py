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


POLICY = "数字使用显式单位和独立的正负公差表达式，保留数值类型和原文起止点。"
STAGE = "lens_spans"


class LensSpans(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    normalized: StrictStr
    offsets: JsonValue

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if len(self.normalized) != len(self.offsets):
            raise ValueError("每个规格字符都应有原文区间")
        if any(len(piece) != 2 or piece[0] >= piece[1] for piece in self.offsets):
            raise ValueError("规格原文区间有倒序")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        self.stage = STAGE
        self.fields = fields
        super().__init__(f"{STAGE} 输入无效：" + "、".join(field["field"] for field in fields))


def decode(values: Mapping) -> LensSpans:
    try:
        return LensSpans.model_validate(values)
    except ValidationError as error:
        issues = []
        for failure in error.errors(include_input=False, include_context=False, include_url=False):
            key = ".".join(str(piece) for piece in failure["loc"])
            issues.append({"field": key, "kind": failure["type"]})
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = LensSpans.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
