import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile, ZipInfo

from commons_engine import (Approval, DataError, Engine, UnsupportedOperation, VERSION,
                            digest, discover, encode, package_bytes, parse)
from commons_engine.algorithms import (active, blocked_by, compare_observations, dependency_order,
                                       question_score, resolve, scope_test, score_tuple)
from tests.samples import manuscripts, observatories, op, ref, row


def approval(doc, **changes):
    data = {"status": "approved", "dataset": doc["dataset"], "edition": doc["edition"],
            "document": digest(encode(doc)), "engine": VERSION, "evidence": digest(encode(doc["evidence"])),
            "policy": "a" * 64, "report": "b" * 64, "review": "c" * 64,
            "from": "2020-01-01T00:00:00Z", "until": "2090-01-01T00:00:00Z", **changes}
    return encode(data)


def approved(doc):
    raw = approval(doc)
    return Approval(raw, expected_sha256=digest(raw))


class Interpretation(unittest.TestCase):
    def setUp(self):
        self.doc = observatories()
        self.engine = Engine(self.doc)

    def test_describe_resolve_query(self):
        desc = self.engine.describe()
        self.assertEqual(desc["operations"]["eligible"]["inputs"], {"id": "string", "minimum": "integer"})
        self.assertEqual(self.engine.run("open", id="pEak")["value"]["id"], "w")
        self.assertEqual(self.engine.run("find", query="e")["value"], ["e", "w"])
        self.assertEqual(self.engine.run("uses", id="w")["value"][0]["label"], "South")
        self.assertEqual(self.engine.run("order", id="w")["value"], ["s"])
        self.assertEqual(self.engine.run("order", id="s")["value"], [])
        with self.assertRaisesRegex(DataError, "unknown identifier"):
            self.engine.run("open", id="other")
        with self.assertRaises(UnsupportedOperation):
            self.engine.run("forecast")
        with self.assertRaisesRegex(DataError, "ambiguous"):
            resolve(["a", "b"], "C", identity=str, aliases=lambda _: ["c"])

    def test_dependencies_start_at_the_requested_record(self):
        # Lexically first node "a" is reachable only under the second child.
        graph = {"r": ["c", "b"], "b": [], "c": ["a", "b"], "a": [], "other": []}
        values = {"ready": True, "altitude": 1, "instruments": []}
        for keys in (list(graph), sorted(graph)):
            self.doc["records"] = [
                row(k, k, values, links=[{"relation": "uses", "id": dep, **ref()} for dep in graph[k]])
                for k in keys]
            engine = Engine(self.doc)
            self.assertEqual(engine.run("order", id="r")["value"], ["b", "a", "c"])
            self.assertEqual(engine.run("order", id="c")["value"], ["a", "b"])
            self.assertEqual(engine.run("order", id="other")["value"], [])

    def test_comparison_field_order_survives_json_transport(self):
        info = parse(encode(self.engine.describe()))
        names = info["operations"]["contrast"]["fields"]
        self.assertEqual(names, ["ready", "altitude"])
        result = self.engine.run("contrast", left="w", right="s")
        self.assertEqual(names, list(result["value"]))
        names.reverse()
        self.assertEqual(self.engine.describe()["operations"]["contrast"]["fields"], ["ready", "altitude"])

    def test_positive_negative_boundary_unknown(self):
        def test(key, minimum):
            return self.engine.run("eligible", id=key, minimum=minimum)
        self.assertIs(test("w", 300)["value"], True)
        self.assertIs(test("w", 301)["value"], False)
        self.assertIs(test("s", 300)["value"], False)
        self.assertIsNone(test("e", 0)["value"])
        self.assertEqual(test("e", 0)["status"], "unresolved")
        self.assertEqual(self.engine.run("above", minimum=301)["value"],
                         {"matched": ["s"], "excluded": ["w"], "unresolved": ["e"]})
        report = self.engine.run("contrast", left="s", right="e")
        self.assertIs(report["value"]["ready"]["equal"], False)
        self.assertIsNone(report["value"]["altitude"]["equal"])
        self.assertTrue(report["trace"][0]["evidence"])
        for args in ({"id": "s"}, {"id": "s", "minimum": True}, {"id": "s", "minimum": 1, "x": 0}):
            with self.assertRaises(DataError):
                self.engine.run("eligible", **args)

    def test_ties_and_exclusions(self):
        self.assertEqual(self.engine.run("prefer", sensor="IR")["value"]["leaders"], ["w"])
        result = self.engine.run("prefer", sensor="other")["value"]
        self.assertEqual(result["leaders"], ["e", "w"])
        self.assertEqual(result["excluded"][0]["id"], "s")

    def test_order_and_input_isolation(self):
        doc = self.doc
        op = doc["rules"]["operations"]["eligible"]
        op["expression"] = {"const": False}
        identity = self.engine.identity
        identity["edition"] = "2.0.0"
        report = self.engine.run("open", id="s")
        report["value"]["facts"]["ready"]["value"] = True
        report["trace"][0]["evidence"]["observation"]["status"] = "refuted"
        one = self.engine.run("eligible", id="w", minimum=0)
        two = self.engine.run("eligible", minimum=0, id="w")
        self.assertEqual(encode(one), encode(two))
        self.assertTrue(one["value"])
        self.assertFalse(self.engine.run("eligible", id="s", minimum=0)["value"])
        self.assertEqual(one["identity"]["edition"], "1.0.0")

    def test_dataset_only_upgrade(self):
        doc = self.doc
        doc["records"].append(row("n", "North", {"ready": True, "altitude": 380, "instruments": []},
                                  links=[{"id": "w", "relation": "uses", **ref()}]))
        doc["edition"] = doc["rules"]["edition"] = "1.1.0"
        doc["rules"]["operations"]["closed"] = op("rule", "Identifies closed sites.", inputs={},
                                                output="boolean", expression={"not": [{"field": "ready"}]})
        newer = Engine(doc)
        self.assertEqual(newer.run("order", id="n")["value"], ["s", "w"])
        self.assertTrue(newer.run("closed", id="s")["value"])
        with self.assertRaises(UnsupportedOperation):
            self.engine.run("closed", id="s")
        self.assertEqual(self.engine.describe()["records"], 3)

    def test_composition(self):
        engine = Engine(manuscripts())
        def card(key, loose=False):
            return engine.run("card", id=key, note=True, loose=loose)["value"]
        self.assertEqual(card("m1")["text"], "SKETCHES\nBound")
        self.assertEqual(card("m1", True)["conflicts"], [["bound", "loose"]])
        self.assertIsNone(card("m1", True)["text"])
        self.assertIsNone(card("m2")["text"])
        self.assertEqual(engine.run("title", id="m2")["value"], "city views")
        doc = manuscripts()
        doc["rules"]["operations"]["card"]["parts"]["bound"]["excludes"] = ["title"]
        with self.assertRaisesRegex(DataError, "contradictory"):
            Engine(doc)

    def test_conflicting_or_incomplete_evidence(self):
        for state, expected in (("conflicting", "conflicting"), ("withdrawn", "unresolved"),
                                ("unknown", "unresolved"), ("refuted", "unresolved")):
            self.doc["evidence"]["observation"]["status"] = state
            engine = Engine(self.doc, approval=approved(self.doc))
            result = engine.run("eligible", id="w", minimum=0)
            self.assertEqual(result["status"], expected)
            self.assertIsNone(result["value"])
        self.doc["evidence"]["observation"]["status"] = "provisional"
        engine = Engine(self.doc, approval=approved(self.doc))
        self.assertEqual(engine.run("eligible", id="w", minimum=0)["status"], "unqualified")

    def test_cross_index_reference(self):
        other = Engine(manuscripts())
        link = {"relation": "cites", "id": "m1", "evidence": ["observation"],
                "external": {"dataset": "manuscripts", "edition": "1.0.0", "digest": other.identity["sha256"]}}
        self.doc["records"][0]["links"].append(link)
        self.doc["rules"]["operations"]["cites"] = op("traverse", "Open a citation.", relation="cites")
        self.assertEqual(Engine(self.doc).run("cites", id="w")["status"], "unresolved")
        reply = Engine(self.doc, references=[other], approval=approved(self.doc)).run("cites", id="w")
        self.assertEqual(reply["value"][0]["label"], "Atlas")
        self.assertEqual(len(reply["trace"]), 2)
        self.assertEqual(reply["status"], "unqualified")
        link["external"]["edition"] = "2.0.0"
        with self.assertRaisesRegex(DataError, "differs"):
            Engine(self.doc, references=[other])

    def test_invalid_definitions(self):
        for path, bad in [
            (("contract",), "other"), (("requires",), ["future"]),
            (("records", 0, "evidence"), []), (("records", 0, "links", 0, "id"), "other"),
            (("records", 0, "id"), "s"), (("records", 0, "facts", "ready", "value"), 0),
            (("records", 1, "links"), [{"id": "w", "relation": "uses", **ref()}]),
            (("records", 0, "facts", "ready", "evidence"), ["missing"]),
            (("rules", "operations", "eligible", "expression"), {"python": "exit()"}),
            (("rules", "operations", "eligible", "expression"), {"field": "none"}),
            (("rules", "operations", "eligible", "output"), "string"),
            (("rules", "operations", "prefer", "criteria"), []),
            (("source",), "main"), (("schema", "edition"), "current"),
        ]:
            doc = observatories()
            item = doc
            for key in path[:-1]:
                item = item[key]
            item[path[-1]] = bad
            with self.subTest(path=path, bad=bad), self.assertRaises(DataError):
                Engine(doc)
        self.doc["rules"]["operations"]["eligible"]["expression"] = {
            "all": [{"eq": [{"field": "ready"}, {"const": flag}]} for flag in [True, False]]}
        with self.assertRaisesRegex(DataError, "contradictory"):
            Engine(self.doc)


class Distribution(unittest.TestCase):
    def test_directory_read_is_sized_to_the_input(self):
        from unittest.mock import MagicMock
        from commons_engine.package import MAX_ARCHIVE, _bounded

        path = MagicMock()
        path.stat.return_value.st_size = 3
        stream = path.open.return_value.__enter__.return_value
        stream.read.return_value = b"abc"
        self.assertEqual(_bounded(path, MAX_ARCHIVE), b"abc")
        stream.read.assert_called_once_with(4)
        for payload in (b"ab", b"abcd"):
            stream.read.return_value = payload
            with self.subTest(payload=payload), self.assertRaisesRegex(DataError, "size changed"):
                _bounded(path, MAX_ARCHIVE)
        path.stat.return_value.st_size = MAX_ARCHIVE + 1
        with self.assertRaisesRegex(DataError, "size limit"):
            _bounded(path, MAX_ARCHIVE)

    def test_retained_bytes_and_approved_manifest(self):
        doc = observatories()
        files = {"archive/raw.txt": b"retained bytes"}
        doc["attachments"] = {k: digest(v) for k, v in files.items()}
        pin = approved(doc)
        with self.assertRaisesRegex(DataError, "checked package"):
            Engine(doc, approval=pin)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.zip"
            path.write_bytes(package_bytes(doc, files))
            runtime, data = Engine.open_product(path, approval=pin)
            path.unlink()
            self.assertEqual(data, files)
            self.assertEqual(runtime.run("open", id="w")["status"], "qualified")
            data["archive/raw.txt"] += b"!"
            with self.assertRaisesRegex(DataError, "modified attachment"):
                runtime.attachment("archive/raw.txt", data["archive/raw.txt"])

    def test_no_executable_links_or_file_as_directory(self):
        for names in (["module.Py"], ["Folder", "folder/record.json"], ["knowledge.json/record"]):
            doc = observatories()
            doc["attachments"] = {name: digest(b"x") for name in names}
            with self.subTest(names=names), self.assertRaises(DataError):
                Engine(doc)
        doc = observatories()
        doc["attachments"] = {"source.txt": digest(b"raw")}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bad.zip"
            for mode in (0o120644, 0o100755, 0o040644):
                with ZipFile(path, "w") as archive:
                    archive.writestr("knowledge.json", encode(doc))
                    info = ZipInfo("source.txt")
                    info.create_system = 3
                    info.external_attr = mode << 16
                    archive.writestr(info, b"raw")
                with self.subTest(mode=mode), self.assertRaisesRegex(DataError, "ZIP member"):
                    Engine.open_product(path)

    def test_validation_uses_only_cited_keys(self):
        from commons_engine.definitions import _basis

        class Inventory(dict):
            def keys(self):
                raise AssertionError("traversed the complete evidence inventory")

        ledger = Inventory.fromkeys(str(x) for x in range(40000))
        _basis({"evidence": ["0", "39999"]}, ledger, "test")
        with self.assertRaisesRegex(DataError, "40000"):
            _basis({"evidence": ["0", "40000"]}, ledger, "test")

    def test_external_authority_and_replay(self):
        doc = observatories()
        raw = approval(doc)
        with self.assertRaisesRegex(DataError, "untrusted"):
            Approval(raw, expected_sha256="0"*64)
        engine = Engine(doc, approval=approved(doc))
        self.assertEqual(engine.run("open", id="w")["status"], "qualified")
        self.assertEqual(Engine(doc).run("open", id="w")["status"], "unqualified")
        expired = approval(doc, until="2020-01-02T00:00:00Z")
        with self.assertRaisesRegex(DataError, "interval"):
            Approval(expired, expected_sha256=digest(expired))
        past = Approval(expired, expected_sha256=digest(expired), replay_at="2020-01-01T00:00:00Z")
        self.assertEqual(Engine(doc, approval=past).run("open", id="w")["status"], "historical")
        with self.assertRaisesRegex(DataError, "interval"):
            Approval(expired, expected_sha256=digest(expired), replay_at="2020-01-02T00:00:00Z")
        doc["records"][0]["label"] = "changed"
        with self.assertRaisesRegex(DataError, "does not cover"):
            Engine(doc, approval=past)

    def test_replay_time_round_trip_and_version_isolation(self):
        doc = observatories()
        instant = "2020-01-01T00:00:00Z"
        raw = approval(doc, until="2020-01-02T00:00:00Z")

        def replay(stamp):
            historical = Approval(raw, expected_sha256=digest(raw), replay_at=stamp)
            return Engine(doc, approval=historical).run("open", id="w")

        first = replay(instant)
        stamp = first["identity"]["approval"]["replay_at"]
        self.assertEqual(stamp, instant)
        self.assertEqual(first["status"], "historical")
        self.assertEqual(first, replay(stamp))
        for version in ("1.2.0", "1.2.1-dev.1", "1.2.1-dev.2", "1.2.1"):
            earlier = approval(doc, engine=version)
            with self.subTest(version=version), self.assertRaisesRegex(DataError, "incompatible"):
                Approval(earlier, expected_sha256=digest(earlier), replay_at=instant)

    def test_package_integrity_and_discovery(self):
        doc = observatories()
        attachments = {"data/observation": b"raw observation"}
        doc["attachments"] = {k: digest(v) for k, v in attachments.items()}
        with TemporaryDirectory() as folder:
            root = Path(folder)
            file = root / "one.zip"
            file.write_bytes(package_bytes(doc, attachments))
            self.assertEqual(file.read_bytes(), package_bytes(doc, attachments))
            engine = Engine.open(file)
            self.assertEqual(engine.describe()["records"], 3)
            self.assertEqual(discover([file], dataset="observatories", approvals={}), {})
            pins = {engine.identity["sha256"]: approved(doc)}
            got = discover([file], dataset="observatories", edition="1.0.0", approvals=pins)
            self.assertEqual(list(got), ["1.0.0"])
            with self.assertRaisesRegex(DataError, "digest"):
                Engine.open(file, sha256="0" * 64)
            with ZipFile(file, "a") as z:
                z.writestr("../bad", b"x")
            with self.assertRaisesRegex(DataError, "undeclared"):
                Engine.open(file)
            (root/"knowledge.json").write_bytes(encode(doc))
            (root/"data").mkdir()
            (root/"data"/"observation").write_bytes(b"modified")
            with self.assertRaisesRegex(DataError, "digest mismatch"):
                Engine.open(root)
            doc["attachments"] = {"../data": "0" * 64}
            with self.assertRaisesRegex(DataError, "unsafe"):
                Engine(doc)

    def test_cli_reads_one_complete_input_and_requires_replay_receipt(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "knowledge.json"
            path.write_bytes(encode(manuscripts()))
            args = [sys.executable, "-B", "-m", "commons_engine", str(path)]
            operation = args + ["title", "--input", "-"]
            boundary = b'{"id":"m1"}'.ljust(1024 * 1024)
            result = subprocess.run(operation, input=boundary, capture_output=True, check=True)
            self.assertEqual(json.loads(result.stdout)["value"], "sketches")
            for suffix in (b" ", b" {}"):
                with self.subTest(suffix=suffix):
                    result = subprocess.run(operation, input=boundary + suffix, capture_output=True)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, b"")
                    self.assertIn("limit", json.loads(result.stderr)["error"])
            result = subprocess.run(args + ["--replay-at", ""], capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")

    def test_compact_utf8_boundary_in_api_and_cli(self):
        with TemporaryDirectory() as folder:
            doc = observatories()
            path = Path(folder) / "knowledge.json"
            path.write_bytes(encode(doc))
            args = [sys.executable, "-B", "-m", "commons_engine", str(path)]
            empty = subprocess.run(args + [""], capture_output=True)
            self.assertEqual(empty.returncode, 3)
            self.assertEqual(json.loads(empty.stderr)["kind"], "UnsupportedOperation")
            self.assertEqual(json.loads(subprocess.check_output(args)), Engine(doc).describe())
            query = "é" * ((1024 * 1024 - len(b'{"query":""}')) // 2)
            payload = encode({"query": query}).removesuffix(b"\n")
            self.assertEqual(len(payload), 1024 * 1024)
            command = args + ["find", "--input", "-"]
            reply = subprocess.check_output(command, input=payload)
            self.assertEqual(json.loads(reply), Engine(doc).run("find", query=query))
            with self.assertRaisesRegex(DataError, "limit"):
                Engine(doc).run("find", query=query + "x")
            over = subprocess.run(command, input=payload[:-2] + b'x"}', capture_output=True)
            self.assertEqual(over.returncode, 1)
            self.assertIn("limit", json.loads(over.stderr)["error"])

    def test_json_and_cli(self):
        for raw in (b'{"a":1,"a":2}', b'{"x":NaN}', b'{"a":"\\ud800"}', b'[1.4]', b'\xff'):
            with self.assertRaises(DataError):
                parse(raw)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "knowledge.json"
            path.write_bytes(encode(manuscripts()))
            args = [sys.executable, "-B", "-m", "commons_engine", str(path)]
            good = subprocess.run(args + ["title", "--input", '{"id":"m1"}'], capture_output=True, check=True)
            self.assertEqual(json.loads(good.stdout)["value"], "sketches")
            bad = subprocess.run(args + ["removed"], capture_output=True)
            self.assertEqual(bad.returncode, 3)
            self.assertEqual(json.loads(bad.stderr)["kind"], "UnsupportedOperation")


class GeneralAlgorithms(unittest.TestCase):
    def test_boolean_scope_is_distinct_from_integer_scope(self):
        for value, target in ((1, True), (True, 1), (0, False), (False, 0)):
            self.assertEqual(scope_test({"x": target, "y": 3}, {"x": value}), (False, ("y",)))
            self.assertEqual(scope_test({"x": target}, {"x": target}), (True, ()))

    def test_failed_scope_preserves_missing_fields_in_either_order(self):
        constraints = {"tier": 3, "region": "a", "day": 1}
        values = {"tier": 2, "region": None}
        self.assertEqual(scope_test(constraints, values), (False, ("day", "region")))
        self.assertEqual(scope_test(dict(reversed(constraints.items())), values), (False, ("day", "region")))
        self.assertEqual(scope_test(constraints, {**values, "tier": 3}), (None, ("day", "region")))
        self.assertEqual(scope_test(constraints, constraints), (True, ()))

    def test_graph_and_criteria(self):
        graph = {"a": ["b"], "b": ["c"], "c": [], "d": []}
        self.assertEqual(dependency_order(graph), ["c", "b", "a", "d"])
        self.assertEqual(blocked_by(graph, {"c"}), {"a", "b", "c"})
        self.assertTrue(active({"x": ["A"]}, {"y": ["B"], "z": ["C"]}, {"x": "A", "z": "C"}))
        self.assertEqual(scope_test({"x": 1}, {}), (None, ("x",)))
        self.assertEqual(scope_test({"x": 1}, {"x": 0}), (False, ()))
        self.assertEqual(score_tuple({"x": 1, "y": 3}, [("x", -1), ("y", 1)]), (-1, 3))

    def test_incomplete_signal_and_multisets(self):
        score = question_score([("ok",), ("unknown",), None], scoped=0, separation=0, complexity=1,
                               unresolved={"unknown"}, missing_weight=0.2, scoped_weight=0.1,
                               singleton_weight=0.1, difficulty_weight=0.3)
        self.assertAlmostEqual(score["score"], 0.4/3)
        a = [("one", "here", "a"), ("one", "here", "b")]
        self.assertEqual(compare_observations(a, a[::-1], None, {"equal": "="}), "=")
        self.assertEqual(compare_observations(a, a[:1], None, {"scope": "!"}), "!")
