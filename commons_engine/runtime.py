"""Public runtime for immutable knowledge products."""

from copy import deepcopy
from pathlib import Path
from collections import defaultdict

from .algorithms import (UnsupportedOperation, dependency_order, require,
                         resolve, search, tied_leaders)
from .definitions import PROFILES, dependency_graph, validate
from .expressions import evaluate, fields, type_of
from .package import CONTRACT, VERSION, Approval, _read, digest, encode, parse, read_package

_UNRESOLVED = {"conflicting", "unknown", "refuted", "withdrawn", "insufficient", "inapplicable"}


class Engine:
    """One independently versioned dataset, with optional approved offline references."""

    def __init__(self, document, *, sha256=None, approval=None, references=()):
        doc = parse(encode(document))
        require(approval is None or not isinstance(doc, dict) or not doc.get("attachments"),
                "an approved document with attachments must be opened as a checked package")
        self._bind(doc, sha256=sha256, approval=approval, references=references)

    def _bind(self, doc, *, sha256=None, approval=None, references=()):
        self._doc = doc
        self._records = validate(doc)
        self._operations = doc["rules"]["operations"]
        self._digest = digest(encode(doc))
        require(sha256 is None or sha256 == self._digest, "unexpected knowledge digest")
        require(approval is None or isinstance(approval, Approval), "expected an external approval")
        self._approval = approval
        self._identity = {
            "dataset": doc["dataset"], "edition": doc["edition"], "source": doc["source"],
            "sha256": self._digest, "engine": VERSION, "contract": CONTRACT,
            "schema": doc["schema"]["id"], "schema_edition": doc["schema"]["edition"],
            "schema_sha256": digest(encode(doc["schema"])),
            "rules_edition": doc["rules"]["edition"], "rules_sha256": digest(encode(doc["rules"])),
            "approval": approval.match(doc, self._digest) if approval else None,
        }
        self._references = {}
        for target in references:
            require(isinstance(target, Engine), "expected an explicit reference engine")
            key = target._digest
            require(key not in self._references, "duplicate referenced dataset")
            self._references[key] = target
        for row in self._records.values():
            for link in row["links"]:
                pin = link.get("external")
                if pin and pin["digest"] in self._references:
                    self._resolve_external(pin, link["id"])

    @classmethod
    def _checked(cls, doc, **options):
        engine = cls.__new__(cls)
        engine._bind(doc, **options)
        return engine

    @classmethod
    def open(cls, path, **options):
        """Load a single JSON document, local directory or bounded ZIP package."""
        return cls._checked(read_package(path), **options)

    @classmethod
    def open_product(cls, path, **options):
        """Return the interpreter and verified attachment bytes from the same read."""
        attachments = {}
        doc = _read(path, attachments)
        return cls._checked(doc, **options), attachments

    @property
    def identity(self):
        if self._approval:
            self._approval.check_time()
        return deepcopy(self._identity)

    def describe(self):
        return {**self.identity, "fields": deepcopy(self._doc["schema"]["fields"]),
                "coverage": deepcopy(self._doc["coverage"]), "records": len(self._records),
                "operations": {name: {"kind": op["kind"], "explanation": op["explanation"],
                                      "inputs": {**PROFILES[op["kind"]][0], **op.get("inputs", {})},
                                      "output": op.get("output", PROFILES[op["kind"]][1]),
                                      **({"fields": list(op["fields"])} if op["kind"] == "compare" else {})}
                               for name, op in sorted(self._operations.items())}}

    def attachment(self, name, data):
        """Bind bytes read by a domain adapter to this exact manifest."""
        require(self._doc.get("attachments", {}).get(name) == digest(data),
                f"unknown or modified attachment: {name}")
        return data

    def _resolve_external(self, pin, key):
        if pin["digest"] not in self._references:
            return None
        target = self._references[pin["digest"]]
        require(target._doc["dataset"] == pin["dataset"] and target._doc["edition"] == pin["edition"]
                and key in target._records, "referenced index, edition or identity differs")
        return target

    def run(self, operation, /, **arguments):
        if not isinstance(operation, str) or operation not in self._operations:
            raise UnsupportedOperation(f"unsupported operation {operation!r} on {self._doc['dataset']}")
        op = self._operations[operation]
        profile = PROFILES[op["kind"]]
        types = {**profile[0], **op.get("inputs", {})}
        fields(arguments, types, at=operation)
        for key, value in arguments.items():
            require(type_of(value) == types[key], f"{operation}.{key}: expected {types[key]}")
        # The canonical serializer adds a final LF for hashing. It is not request data.
        require(len(encode(arguments)) - 1 <= 1024 * 1024, "argument size limit exceeded")
        call = _Evaluation(self, op, arguments)
        result = call.execute()
        return call.finish(operation, result)


class _Evaluation:
    def __init__(self, engine, op, args):
        self.engine = engine
        self.op = op
        self.args = args
        self.sources = defaultdict(set)
        self.unknown = set()
        self._blocked = bool(_UNRESOLVED.intersection(self._use(op)))

    def _use(self, item, engine=None):
        source = engine or self.engine
        refs = item["evidence"]
        self.sources[source].update(refs)
        return [source._doc["evidence"][ref]["status"] for ref in refs]

    def _row(self, key):
        row = resolve(self.engine._records.values(), key, identity=lambda r: r["id"],
                      aliases=lambda r: (r["label"], *r["aliases"]))
        self._use(row)
        return row

    def _value(self, row, key):
        fact = row["facts"][key]
        states = self._use(fact)
        if (fact["value"] is None or _UNRESOLVED.intersection(states)
                or _UNRESOLVED.intersection(self._use(row))):
            self.unknown.add((row["id"], key))
            return None
        return fact["value"]

    def _test(self, expr, row):
        self._use(row)
        return evaluate(expr, lambda name: self._value(row, name), self.args)

    def execute(self):
        op, args, records = self.op, self.args, self.engine._records
        kind = op["kind"]
        if self._blocked:
            return None
        if kind == "search":
            rows = search(records.values(), args["query"],
                          names=lambda r: (r["id"], r["label"], *r["aliases"]),
                          order=lambda r: (r["label"].casefold(), r["id"]))
            for row in rows:
                self._use(row)
            return [row["id"] for row in rows]
        if kind == "compare":
            a, b = self._row(args["left"]), self._row(args["right"])
            result = {}
            for key in op["fields"]:
                x, y = self._value(a, key), self._value(b, key)
                result[key] = {"left": x, "right": y, "equal": None if x is None or y is None else x == y}
            return result
        if kind == "filter":
            result = {"matched": [], "unresolved": [], "excluded": []}
            for key, row in sorted(records.items()):
                decision = self._test(op["expression"], row)
                result[{None: "unresolved", True: "matched", False: "excluded"}[decision]].append(key)
            return result
        if kind == "rank":
            return self._rank(records)
        row = self._row(args["id"])
        if kind == "get":
            for key in row["facts"]:
                self._value(row, key)
            for link in row["links"]:
                self._use(link)
            return row
        if kind == "rule":
            return self._test(op["expression"], row)
        if kind == "compose":
            return self._compose(row)
        if kind == "dependencies":
            graph = dependency_graph(records, op["relation"])
            ordered = dependency_order(graph, start=row["id"])
            for key in ordered:
                self._use(records[key])
                for link in records[key]["links"]:
                    if link["relation"] == op["relation"]:
                        self._use(link)
            return ordered[:-1]  # The requested record is always last in its own postorder.
        if kind == "traverse":
            result = []
            for link in row["links"]:
                if link["relation"] != op["relation"]:
                    continue
                self._use(link)
                target = (self.engine._resolve_external(link["external"], link["id"])
                          if "external" in link else self.engine)
                if target is None:
                    self.unknown.add((row["id"], link["relation"]))
                    result.append({"link": link, "resolved": False})
                else:
                    other = target._records[link["id"]]
                    self._use(other, target)
                    result.append({"link": link, "resolved": True, "label": other["label"]})
            return result
        raise UnsupportedOperation(kind)

    def _rank(self, records):
        ranked, rejected, incomplete = [], [], []
        for key, row in sorted(records.items()):
            points, missing, conflict = 0, False, False
            decisions = []
            for rule in self.op["criteria"]:
                blocked = _UNRESOLVED.intersection(self._use(rule))
                value = None if blocked else self._test(rule["when"], row)
                decisions.append(value)
                if value is True:
                    points += rule["weight"]
                if value is False and rule["required"]:
                    conflict = True
                if value is None:
                    missing = True
            item = {"id": key, "score": points, "criteria": decisions}
            (rejected if conflict else incomplete if missing else ranked).append(item)
        ranked.sort(key=lambda item: (-item["score"], item["id"]))
        leaders = tied_leaders(ranked, lambda item: (item["score"],))
        return {"ranked": ranked, "excluded": rejected, "unresolved": incomplete,
                "leaders": [item["id"] for item in leaders]}

    def _compose(self, row):
        parts = self.op["parts"]
        order = dependency_order({k: part["requires"] for k, part in parts.items()})
        selected, pending = [], []
        for key in order:
            part = parts[key]
            blocked = _UNRESOLVED.intersection(self._use(part))
            applies = None if blocked else self._test(part["when"], row)
            if applies is None:
                pending.append(key)
            elif applies:
                selected.append(key)
        missing, conflicts = set(), set()
        for key in selected:
            missing.update(set(parts[key]["requires"]).difference(selected, pending))
            conflicts.update(tuple(sorted((key, peer))) for peer in set(parts[key]["excludes"]) & set(selected))
        fragments = []
        length = len(self.op["separator"]) * max(len(selected) - 1, 0)
        for key in selected:
            fragment = self._test(parts[key]["text"], row)
            length += len(fragment or "")
            require(length <= 4_194_304, "composition exceeds the operation limit")
            fragments.append(fragment)
        complete = selected and not (pending or missing or conflicts or None in fragments)
        return {"parts": selected, "unresolved": pending, "missing": sorted(missing),
                "conflicts": [list(pair) for pair in sorted(conflicts)],
                "text": self.op["separator"].join(fragments) if complete else None}

    def finish(self, operation, result):
        trace, statuses, approved, historical = [], set(), True, False
        for engine, refs in sorted(self.sources.items(), key=lambda pair: pair[0]._digest):
            identity = engine.identity
            ledger = {key: engine._doc["evidence"][key] for key in sorted(refs)}
            statuses.update(ref["status"] for ref in ledger.values())
            approved = approved and bool(identity["approval"])
            historical = historical or bool(identity["approval"] and identity["approval"]["replay_at"])
            trace.append({"identity": identity, "evidence": ledger})
        if "conflicting" in statuses:
            status = "conflicting"
        elif self.unknown or statuses.intersection(_UNRESOLVED) or result is None:
            status = "unresolved"
        elif not approved or statuses != {"supported"}:
            status = "unqualified"
        elif historical:
            status = "historical"
        else:
            status = "qualified"
        return {"identity": self.engine.identity, "operation": operation, "status": status,
                "input_sha256": digest(encode(self.args)), "operation_sha256": digest(encode(self.op)),
                "explanation": self.op["explanation"], "trace": deepcopy(trace),
                "unknown": [{"id": key, "field": field} for key, field in sorted(self.unknown)],
                "value": deepcopy(result)}


def discover(paths, *, dataset, approvals, edition=None):
    """Only explicitly approved immutable editions are eligible. Never pick 'latest'."""
    found = {}
    for path in sorted(map(Path, paths)):
        doc = read_package(path)
        if doc.get("dataset") != dataset or (edition is not None and doc.get("edition") != edition):
            continue
        pin = digest(encode(doc))
        approval = approvals.get(pin)
        if approval is None:
            continue
        engine = Engine._checked(doc, sha256=pin, approval=approval)
        version = engine.identity["edition"]
        require(version not in found or found[version].identity == engine.identity,
                f"ambiguous edition {version}")
        found[version] = engine
    return found
