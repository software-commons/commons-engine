"""Synthetic domains only. No fixture is a certification or a published assertion."""


def ref(key="observation"):
    return {"evidence": [key]}


def op(kind, explanation, **details):
    return {"kind": kind, **ref(), "explanation": explanation, **details}


def row(key, label, values, *, aliases=None, links=None):
    return {"id": key, "label": label, "aliases": aliases or [], "links": links or [],
            "facts": {k: {"value": v, **ref()} for k, v in values.items()}, **ref()}


def doc(domain, schema, rows, ops):
    return {"contract": "software-commons/1.0", "dataset": domain, "edition": "1.0.0",
            "source": "a" * 40, "requires": sorted({o["kind"] for o in ops.values()}),
            "schema": {"id": domain + "/attributes", "edition": "1.0.0", "fields": schema},
            "coverage": {"scope": "Synthetic conformance example", "limitations": ["Small fixture"],
                         "exclusions": {"forecast": "No observations of future events"}},
            "rules": {"edition": "1.0.0", "operations": ops},
            "evidence": {"observation": {"status": "supported", "revision": "1",
                                         "locator": "fixture/synthetic-observation/1"}},
            "records": rows}


def observatories():
    altitude = {"field": "altitude"}
    high = {"lte": [{"input": "minimum"}, altitude]}
    ready = {"field": "ready"}
    rule = {"all": [ready, high]}
    return doc("observatories", {"altitude": "integer", "ready": "boolean", "instruments": "strings"}, [
        row("w", "West", {"altitude": 300, "ready": True, "instruments": ["UV", "IR"]},
            aliases=["Peak"], links=[{"relation": "uses", "id": "s", **ref()}]),
        row("s", "South", {"altitude": 450, "ready": False, "instruments": ["IR"]}),
        row("e", "East", {"altitude": None, "ready": True, "instruments": []}),
    ], {
        "open": op("get", "Resolve an observation by identity or alias."),
        "find": op("search", "Match labels and identifiers literally."),
        "contrast": op("compare", "Compare readiness and measured height.", fields=["ready", "altitude"]),
        "uses": op("traverse", "Open supporting stations.", relation="uses"),
        "order": op("dependencies", "Visit prerequisites before dependents.", relation="uses"),
        "eligible": op("rule", "Requires a ready station at or above the minimum.",
                       inputs={"minimum": "integer"}, expression=rule, output="boolean"),
        "above": op("filter", "Compare measured height with the threshold.",
                    inputs={"minimum": "integer"}, expression=high),
        "prefer": op("rank", "Prefer the requested sensor among ready instruments.",
                     inputs={"sensor": "string"}, criteria=[
                         {"when": ready, "required": True, "weight": 1, **ref()},
                         {"when": {"contains": [{"field": "instruments"}, {"input": "sensor"}]},
                          "required": False, "weight": 5, **ref()}]),
    })


def manuscripts():
    def section(when, text, dependencies, excludes=None):
        return {"when": when, "text": text, "requires": dependencies, "excludes": excludes or [], **ref()}
    return doc("manuscripts", {"title": "string", "bound": "boolean"}, [
        row("m1", "Atlas", {"title": "Sketches", "bound": True}),
        row("m2", "Folio", {"title": "City views", "bound": None}),
    ], {
        "card": op("compose", "Place the title before any binding note.", separator="\n",
                   inputs={"note": "boolean", "loose": "boolean"},
                   parts={"title": section({"const": True}, {"upper": [{"field": "title"}]}, []),
                          "bound": section({"all": [{"input": "note"}, {"field": "bound"}]},
                                           {"const": "Bound"}, ["title"], ["loose"]),
                          "loose": section({"input": "loose"}, {"const": "Loose"}, ["title"])}),
        "title": op("rule", "Normalize the title for a shelf card.", inputs={},
                    expression={"lower": [{"field": "title"}]}, output="string"),
    })
