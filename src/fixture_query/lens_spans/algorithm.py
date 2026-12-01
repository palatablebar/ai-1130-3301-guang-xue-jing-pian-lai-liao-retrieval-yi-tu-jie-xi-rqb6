from .contracts import LensSpans
import re
from decimal import Decimal


def calculate(request: LensSpans) -> dict:
    normalized = request.normalized
    offsets = request.offsets
    pattern = re.compile(
        r"(?P<tolerance>±|\+/-)\s*(?P<amount>\d+(?:\.\d+)?)\s*(?P<tunit>mm|cm|μm|um)|(?<![.\d])(?P<diameter>\d+(?:\.\d+)?)\s*(?P<dunit>mm|cm|μm|um)"
    )
    if len(offsets) != len(normalized):
        raise ValueError("offset coverage")
    spans = []
    for match in pattern.finditer(normalized):
        first, last = match.span()
        amount = match["amount"] if match["tolerance"] else match["diameter"]
        unit = match["tunit"] if match["tolerance"] else match["dunit"]
        factors = {
            "mm": Decimal(1),
            "cm": Decimal(10),
            "μm": Decimal("0.001"),
            "um": Decimal("0.001"),
        }
        value = Decimal(amount) * factors[unit]
        if not value.is_finite():
            raise ValueError("invalid measure")
        spans.append(
            {
                "kind": "tolerance" if match["tolerance"] else "diameter",
                "mm": float(value),
                "start": offsets[first][0],
                "end": offsets[last - 1][1],
                "token": match.group(),
            }
        )
    return {"measures": spans}


def review(request: LensSpans, output: dict) -> dict:
    if not (all(item["start"] < item["end"] and item["mm"] >= 0 for item in output["measures"])):
        raise ValueError("lens_spans" + " 结果无法与业务输入对账")
    result = {
        "diameter_mentions": sum(row["kind"] == "diameter" for row in output["measures"]),
        "tolerance_mentions": sum(row["kind"] == "tolerance" for row in output["measures"]),
        "estimated_spans": len(output["measures"]),
    }
    return result
