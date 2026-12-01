from .contracts import CoatingDictionary
from collections import defaultdict
import re
import unicodedata as ud


def calculate(request: CoatingDictionary) -> dict:
    normalized = request.normalized
    offsets = request.offsets
    aliases = request.aliases
    if len(offsets) != len(normalized):
        raise ValueError("offset coverage")
    lookup = defaultdict(set)
    for coating, variants in aliases.items():
        for variant in variants:
            token = ud.normalize("NFKC", variant).casefold().strip()
            if token:
                lookup[token].add(coating)
    matches = []
    for term, coats in lookup.items():
        rule = re.escape(term)
        if term.isascii() and term.isalnum():
            rule = r"(?<![a-z0-9])" + rule + r"(?![a-z0-9])"
        for hit in re.finditer(rule, normalized):
            matches.append((hit.start(), -len(term), hit.end(), sorted(coats)))
    seen_until = 0
    coatings = []
    for start, _, end, coats in sorted(matches):
        if start < seen_until:
            continue
        prefix = normalized[max(0, start - 8) : start]
        negated = bool(re.search(r"(排除|不要|不含|without)\s*$", prefix))
        coatings.append(
            {"choices": coats, "negated": negated, "span": [offsets[start][0], offsets[end - 1][1]]}
        )
        seen_until = end
    return {"coatings": coatings}


def review(request: CoatingDictionary, output: dict) -> dict:
    if not (all(bool(row["choices"]) for row in output["coatings"])):
        raise ValueError("coating_dictionary" + " 结果无法与业务输入对账")
    result = {
        "excluded_coating_mentions": sum(row["negated"] for row in output["coatings"]),
        "ambiguous_coating_mentions": sum(len(row["choices"]) > 1 for row in output["coatings"]),
        "available_alias_classes": len(request.aliases),
    }
    return result
