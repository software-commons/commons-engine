"""Validation is complete before any operation is made available."""

import re

from .algorithms import DataError, UnsupportedOperation, dependency_order, require
from .expressions import fields, infer, names, type_of, valid_type
from .package import CONTRACT, _members, is_digest

EDITION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?")
STATUS = frozenset({"supported", "provisional", "conflicting", "unknown", "refuted",
                    "withdrawn", "insufficient", "inapplicable", "policy"})
PROFILES = {
    "get": ({"id": "string"}, "record"),
    "search": ({"query": "string"}, "identifiers"),
    "compare": ({"left": "string", "right": "string"}, "comparison"),
    "traverse": ({"id": "string"}, "targets"),
    "dependencies": ({"id": "string"}, "identifiers"),
    "rule": ({"id": "string"}, None),
    "filter": ({}, "matches"),
    "rank": ({}, "ranking"),
    "compose": ({"id": "string"}, "composition"),
}
EXTRA = {"compare": ("fields",), "traverse": ("relation",), "dependencies": ("relation",),
         "rule": ("inputs", "expression", "output"), "filter": ("inputs", "expression"),
         "rank": ("inputs", "criteria"), "compose": ("inputs", "parts", "separator")}


def _text(name, at):
    require(isinstance(name, str) and name.strip() and not any(ord(c) < 32 for c in name),
            f"{at}: nonempty text required")


def _edition(token):
    require(isinstance(token, str) and EDITION.fullmatch(token), "expected an immutable edition")


def _check_types(items, at):
    require(isinstance(items, dict), f"{at}: expected a type map")
    for name, kind in items.items():
        _text(name, at)
        valid_type(kind)


def _basis(row, inventory, at):
    keys = names(row["evidence"], f"{at}.evidence")
    # Only visit the cited entries. Subtracting a dict_keys view traverses the
    # full ledger once per field, even when the field cites just one record.
    missing = {key for key in keys if key not in inventory}
    require(not missing, f"{at}: unknown evidence {sorted(missing)}")


def _validate_record(row, schema, ledger):
    fields(row, ("id", "label", "aliases", "facts", "evidence", "links"), at="record")
    key = row["id"]
    _text(key, "record id")
    _text(row["label"], key)
    names(row["aliases"], f"{key}.aliases", allow_empty=True)
    _basis(row, ledger, key)
    fields(row["facts"], schema, at=f"{key}.facts")
    for name, fact in row["facts"].items():
        at = f"{key}.{name}"
        fields(fact, ("value", "evidence"), at=at)
        _basis(fact, ledger, at)
        require(fact["value"] is None or type_of(fact["value"]) == schema[name], f"{at}: type mismatch")
    require(isinstance(row["links"], list), f"{key}: expected a list of relations")
    seen = set()
    for link in row["links"]:
        fields(link, ("relation", "id", "evidence"), ("external",), at=f"link from {key}")
        _text(link["id"], "linked identity")
        _text(link["relation"], "relation")
        _basis(link, ledger, f"link from {key}")
        external = link.get("external", {})
        if "external" in link:
            fields(external, ("dataset", "edition", "digest"), at="external reference")
            _text(external["dataset"], "external index")
            _edition(external["edition"])
            require(is_digest(external["digest"]), "unpinned external index")
        token = (link["relation"], link["id"], external.get("digest"))
        require(token not in seen, f"{key}: duplicate relationship")
        seen.add(token)


def _require_type(expr, expected, schema, inputs):
    require(infer(expr, schema, inputs) == expected, f"operation must produce {expected}")


def _parts(op, schema, inputs, evidence):
    parts = op["parts"]
    require(isinstance(parts, dict) and parts and isinstance(op["separator"], str), "invalid composition")
    graph = {}
    for name, part in parts.items():
        _text(name, "part")
        fields(part, ("when", "text", "requires", "excludes", "evidence"), at=name)
        _basis(part, evidence, name)
        _require_type(part["when"], "boolean", schema, inputs)
        _require_type(part["text"], "string", schema, inputs)
        deps = names(part["requires"], name, allow_empty=True)
        excluded = names(part["excludes"], name, allow_empty=True)
        require(not set(excluded).difference(parts) and name not in excluded,
                f"{name}: invalid exclusion")
        graph[name] = deps
    closure = {}
    for name in dependency_order(graph):
        group = {name}.union(*(closure[x] for x in graph[name]))
        require(not any(group.intersection(parts[p]["excludes"]) for p in group),
                f"{name}: contradictory composition dependencies")
        closure[name] = group


def _operation(name, op, schema, evidence, records):
    _text(name, "operation")
    require(isinstance(op, dict) and type(op.get("kind")) is str, f"{name}: missing operation kind")
    kind = op["kind"]
    if kind not in PROFILES:
        raise UnsupportedOperation(f"{name}: unsupported operation kind {kind!r}")
    fields(op, ("kind", "explanation", "evidence", *EXTRA.get(kind, ())), at=name)
    _text(op["explanation"], name)
    _basis(op, evidence, name)
    inputs = op.get("inputs", {})
    _check_types(inputs, name)
    require(not inputs.keys() & PROFILES[kind][0].keys(), f"{name}: reserved input")
    if kind == "compare":
        require(set(names(op["fields"], name)) <= schema.keys(), f"{name}: unknown comparison field")
    if kind in {"traverse", "dependencies"}:
        _text(op["relation"], name)
    if kind == "dependencies":
        graph = dependency_graph(records, op["relation"])
        dependency_order(graph)
    if kind in {"rule", "filter"}:
        _require_type(op["expression"], valid_type(op.get("output", "boolean")), schema, inputs)
    if kind == "compose":
        _parts(op, schema, inputs, evidence)
    if kind == "rank":
        criteria = op["criteria"]
        require(type(criteria) is list and criteria, f"{name}: expected ranking criteria")
        for criterion in criteria:
            fields(criterion, ("when", "weight", "required", "evidence"), at="criterion")
            require(type_of(criterion["weight"]) == "integer" and 0 < criterion["weight"] <= 1000000
                    and type(criterion["required"]) is bool, "invalid ranking criterion")
            _require_type(criterion["when"], "boolean", schema, inputs)
            _basis(criterion, evidence, name)


def dependency_graph(records, relation):
    graph = {}
    for key, row in records.items():
        targets = [link for link in row["links"] if link["relation"] == relation]
        require(all("external" not in link for link in targets),
                "dependency ordering requires local targets")
        graph[key] = [link["id"] for link in targets]
    return graph


def validate(doc):
    fields(doc, ("contract", "dataset", "edition", "source", "requires", "coverage",
                 "schema", "rules", "evidence", "records"), ("attachments",), at="knowledge")
    _members(doc)
    if doc["contract"] != CONTRACT:
        raise UnsupportedOperation(f"unsupported interpretation contract {doc['contract']!r}")
    _text(doc["dataset"], "dataset")
    _edition(doc["edition"])
    require(isinstance(doc["source"], str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", doc["source"]),
            "expected an immutable source revision")
    capabilities = set(names(doc["requires"], "requires"))
    if not capabilities <= PROFILES.keys():
        raise UnsupportedOperation(f"unsupported capabilities: {sorted(capabilities - PROFILES.keys())}")
    scope = doc["coverage"]
    fields(scope, ("scope", "limitations", "exclusions"), at="coverage")
    _text(scope["scope"], "scope")
    names(scope["limitations"], "limitations")
    require(type(scope["exclusions"]) is dict and scope["exclusions"], "document justified exclusions")
    for key, reason in scope["exclusions"].items():
        _text(key, "exclusion")
        _text(reason, key)
    schema = doc["schema"]
    fields(schema, ("id", "edition", "fields"), at="schema")
    _text(schema["id"], "schema identity")
    _edition(schema["edition"])
    _check_types(schema["fields"], "schema")
    require(schema["fields"], "empty schema")
    ledger = doc["evidence"]
    require(isinstance(ledger, dict) and ledger, "missing evidence inventory")
    for key, ref in ledger.items():
        _text(key, "evidence key")
        fields(ref, ("revision", "locator", "status"), at=key)
        _text(ref["revision"], f"{key}.revision")
        _text(ref["locator"], f"{key}.locator")
        require(isinstance(ref["status"], str) and ref["status"] in STATUS, f"{key}: invalid evidence status")
    records = {}
    require(type(doc["records"]) is list and doc["records"], "empty record inventory")
    for row in doc["records"]:
        _validate_record(row, schema["fields"], ledger)
        require(row["id"] not in records, f"duplicate identity {row['id']}")
        records[row["id"]] = row
    for key, row in records.items():
        for link in row["links"]:
            require("external" in link or link["id"] in records, f"{key}: missing linked identity {link['id']}")
    rules = doc["rules"]
    fields(rules, ("edition", "operations"), at="rules")
    _edition(rules["edition"])
    ops = rules["operations"]
    require(isinstance(ops, dict) and ops, "no operations declared")
    for name, op in ops.items():
        try:
            _operation(name, op, schema["fields"], ledger, records)
        except UnsupportedOperation:
            raise
        except DataError as exc:
            raise DataError(f"operation {name}: {exc}") from exc
    require({op["kind"] for op in ops.values()} == capabilities,
            "capability requirements and operation declarations disagree")
    require(not set(ops).intersection(scope["exclusions"]), "operation declared and excluded")
    return records
