from .contracts import RequisitionIntent


def handoff(request: RequisitionIntent, outcome: dict) -> dict:
    """将签发过滤条件转成采购清单，按目录尺寸生成不相交的规格键，避免文字复核时混回排除膜。"""
    constraints = outcome["constraints"]
    if constraints is None:
        prompts = []
        if "MISSING_SIZE" in outcome["reasons"]:
            prompts.append("请确认标称直径和正负公差")
        if "AMBIGUOUS_SIZE" in outcome["reasons"]:
            prompts.append("请从多个规格中选定一个标称尺寸")
        if "NO_CATALOG_SIZE" in outcome["reasons"]:
            prompts.append("请确认是否允许非目录尺寸询价")
        if "TOLERANCE_OUTSIDE_POLICY" in outcome["reasons"]:
            prompts.append("请附图纸许可的来料公差")
        if any("COATING" in reason for reason in outcome["reasons"]):
            prompts.append("请核对需要和排除的镀膜名称")
        return {"queries": [], "questions": prompts}
    filters = []
    for diameter in constraints["diameter_mm"]:
        for surface in constraints["include"]:
            filters.append(
                {
                    "lens_key": f"{surface}:{diameter:g}mm",
                    "nominal_diameter_mm": diameter,
                    "required_surface": surface,
                    "excluded_surfaces": constraints["exclude"],
                }
            )
    return {"queries": filters, "questions": []}
