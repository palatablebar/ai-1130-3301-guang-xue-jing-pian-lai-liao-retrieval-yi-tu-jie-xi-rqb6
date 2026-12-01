from .contracts import RequisitionIntent

from .dispatch import handoff


def calculate(request: RequisitionIntent) -> dict:
    dimensions = request.dimensions
    coatings = request.coatings
    positive = set()
    negative = set()
    ambiguities = []
    for phrase in coatings:
        labels = sorted(set(phrase["choices"]))
        if len(labels) != 1:
            ambiguities.append({"labels": labels, "span": phrase["span"]})
            continue
        target = negative if phrase["negated"] else positive
        target.add(labels[0])
    reasons = []
    if dimensions["status"] != "READY":
        reasons.append(dimensions["status"])
    if positive & negative:
        reasons.append("CONTRADICTORY_COATING")
    if ambiguities:
        reasons.append("AMBIGUOUS_COATING")
    if not positive:
        reasons.append("NO_POSITIVE_COATING")
    constraints = None
    if not reasons:
        constraints = {
            "diameter_mm": dimensions["eligible"],
            "include": sorted(positive),
            "exclude": sorted(negative),
        }
    outcome = {
        "decision": "ISSUE_FILTER" if constraints else "ASK_CLARIFICATION",
        "constraints": constraints,
        "evidence": ambiguities,
        "reasons": reasons,
    }
    outcome["handoff"] = handoff(request, outcome)
    return outcome


def review(request: RequisitionIntent, output: dict) -> dict:
    if not (bool(output["reasons"]) != bool(output["constraints"])):
        raise ValueError("requisition_intent" + " 结果无法与业务输入对账")
    result = {
        "emitted_sizes": len(output["constraints"]["diameter_mm"]) if output["constraints"] else 0,
        "clarifying_questions": len(output["reasons"]),
        "unresolved_coatings": len(output["evidence"]),
    }
    return result
