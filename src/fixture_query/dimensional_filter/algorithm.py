from .contracts import DimensionalFilter
from decimal import Decimal


def calculate(request: DimensionalFilter) -> dict:
    measures = request.measures
    allowed_diameters = request.allowed_diameters
    minimum_tolerance = request.minimum_tolerance
    maximum_tolerance = request.maximum_tolerance
    minimum = Decimal(str(minimum_tolerance))
    maximum = Decimal(str(maximum_tolerance))
    if minimum <= 0 or maximum < minimum:
        raise ValueError("invalid tolerance policy")
    diameters = {Decimal(str(span["mm"])) for span in measures if span["kind"] == "diameter"}
    tolerances = {Decimal(str(span["mm"])) for span in measures if span["kind"] == "tolerance"}

    def no_result(reason):
        return {"dimensions": {"status": reason, "eligible": [], "tolerance": None}}

    if not diameters or not tolerances:
        return no_result("MISSING_SIZE")
    if len(diameters) != 1 or len(tolerances) != 1:
        return no_result("AMBIGUOUS_SIZE")
    center = next(iter(diameters))
    tolerance = next(iter(tolerances))
    if not minimum <= tolerance <= maximum:
        return no_result("TOLERANCE_OUTSIDE_POLICY")
    choices = sorted({Decimal(str(size)) for size in allowed_diameters})
    valid = [float(size) for size in choices if abs(center - size) <= tolerance]
    return {
        "dimensions": {
            "status": "READY" if valid else "NO_CATALOG_SIZE",
            "eligible": valid,
            "tolerance": float(tolerance),
        }
    }


def review(request: DimensionalFilter, output: dict) -> dict:
    if not (set(output["dimensions"]["eligible"]) <= set(request.allowed_diameters)):
        raise ValueError("dimensional_filter" + " 结果无法与业务输入对账")
    result = {
        "nominal_catalog_sizes": len(set(request.allowed_diameters)),
        "matching_diameters": len(output["dimensions"]["eligible"]),
        "scanned_size_mentions": len(request.measures),
    }
    return result
