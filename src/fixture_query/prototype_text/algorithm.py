from .contracts import PrototypeText
import unicodedata as ud


def calculate(request: PrototypeText) -> dict:
    query = request.query
    normalized = []
    intervals = []
    start = 0
    while start < len(query):
        end = start + 1
        while end < len(query) and ud.category(query[end]).startswith("M"):
            end += 1
        piece = ud.normalize("NFKC", query[start:end]).casefold()
        for char in piece:
            if char.isspace():
                if not normalized:
                    continue
                if normalized[-1] == " ":
                    intervals[-1][1] = end
                    continue
                char = " "
            normalized.append(char)
            intervals.append([start, end])
        start = end
    if normalized and normalized[-1] == " ":
        normalized.pop()
        intervals.pop()
    return {"normalized": "".join(normalized), "offsets": intervals}


def review(request: PrototypeText, output: dict) -> dict:
    if not (all(0 <= a < b <= len(request.query) for a, b in output["offsets"])):
        raise ValueError("prototype_text" + " 结果无法与业务输入对账")
    result = {
        "original_characters": len(request.query),
        "retained_characters": len(output["normalized"]),
        "expanded_anchors": len(output["offsets"])
        - len({tuple(span) for span in output["offsets"]}),
    }
    characters_by_source = {}
    for start, stop in output["offsets"]:
        source = request.query[start:stop]
        characters_by_source[source] = characters_by_source.get(source, 0) + 1
    repeated = {
        source: count
        for source, count in characters_by_source.items()
        if count > request.query.count(source)
    }
    result["expanded_source_text"] = repeated
    return result
