"""Regression checks on the default, unapproved Python reader."""

import unittest

from commons_engine import DataError, Engine, UnsupportedOperation, digest, encode
from tests.samples import manuscripts, observatories


CALLS = {
    "open": dict(id="w"),
    "contrast": dict(left="w", right="s"),
    "uses": dict(id="w"),
    "order": dict(id="w"),
    "eligible": dict(id="w", minimum=100),
    "card": dict(id="m1", note=True, loose=False),
    "find": dict(query="West"),
    "above": dict(minimum=100),
    "prefer": dict(sensor="IR"),
}
ACTIVE = ("supported", "provisional", "policy")
BLOCKED = ("conflicting", "unknown", "refuted", "withdrawn", "insufficient", "inapplicable")


def sample(name, state):
    doc = manuscripts() if name == "card" else observatories()
    first, second = doc["records"][:2]
    first["aliases"] += ["Shared", "Unique"]
    second["aliases"] += ["SHARED", first["id"]]
    doc["evidence"]["operation"] = dict(status=state, revision="1", locator="fixture/operation")
    doc["rules"]["operations"][name]["evidence"] = ["operation"]
    return doc


class SelectorOrder(unittest.TestCase):
    def test_arguments_checked_even_for_a_blocked_operation(self):
        for name, args in CALLS.items():
            for state in ACTIVE + BLOCKED:
                with self.subTest(name=name, state=state):
                    reader = Engine(sample(name, state))
                    with self.assertRaises(UnsupportedOperation):
                        reader.run("absent", **args)
                    with self.assertRaises(DataError):
                        reader.run(name, extra=True, **args)
                    for key in args:
                        incomplete = args.copy()
                        del incomplete[key]
                        with self.assertRaises(DataError):
                            reader.run(name, **incomplete)
                        with self.assertRaises(DataError):
                            reader.run(name, **incomplete, **{key: []})

    def test_blocked_operation_traces_no_record(self):
        for name, args in CALLS.items():
            requests = [args]
            for key in sorted({"id", "left", "right"}.intersection(args)):
                requests.extend(dict(args, **{key: value}) for value in ("absent", "shared"))
            for state in BLOCKED:
                doc = sample(name, state)
                reader = Engine(doc)
                for request in requests:
                    with self.subTest(name=name, state=state, request=request):
                        answer = reader.run(name, **request)
                        status = "conflicting" if state == "conflicting" else "unresolved"
                        self.assertEqual(answer["status"], status)
                        self.assertEqual(answer["input_sha256"], digest(encode(request)))
                        self.assertIsNone(answer["value"])
                        self.assertEqual(answer["unknown"], [])
                        self.assertEqual(answer["trace"], [{
                            "identity": reader.identity,
                            "evidence": {"operation": doc["evidence"]["operation"]},
                        }])

    def test_available_operation_resolves_selectors(self):
        for name, args in CALLS.items():
            for state in ACTIVE:
                with self.subTest(name=name, state=state):
                    reader = Engine(sample(name, state))
                    answer = reader.run(name, **args)
                    self.assertIsNotNone(answer["value"])
                    self.assertIn("observation", answer["trace"][0]["evidence"])
                    for key in sorted({"id", "left", "right"}.intersection(args)):
                        self.assertEqual(answer["status"], "unqualified")
                        for value, error in (("absent", "unknown"), ("shared", "ambiguous")):
                            with self.assertRaisesRegex(DataError, error + " identifier"):
                                reader.run(name, **dict(args, **{key: value}))
                        alias = "sOUTh" if key == "right" else "uNIQUE"
                        resolved = reader.run(name, **dict(args, **{key: alias}))
                        self.assertEqual(resolved["value"], answer["value"])

    def test_unconsulted_field_does_not_block_a_rule(self):
        doc = sample("eligible", "supported")
        doc["evidence"]["other"] = dict(status="withdrawn", revision="1", locator="fixture/other")
        doc["records"][0]["facts"]["instruments"]["evidence"] = ["other"]
        answer = Engine(doc).run("eligible", **CALLS["eligible"])
        self.assertIs(answer["value"], True)
        self.assertEqual(answer["status"], "unqualified")
        self.assertEqual(answer["unknown"], [])
        self.assertEqual(set(answer["trace"][0]["evidence"]), {"operation", "observation"})

    def test_withdrawn_field_still_leaves_a_gap_in_a_decisive_result(self):
        doc = sample("eligible", "supported")
        doc["evidence"]["field"] = dict(status="withdrawn", revision="1", locator="fixture/field")
        doc["records"][0]["facts"]["ready"]["evidence"] = ["field"]
        terms = doc["rules"]["operations"]["eligible"]["expression"]["all"]
        for order in ("ready first", "ready last"):
            with self.subTest(order=order):
                answer = Engine(doc).run("eligible", id="w", minimum=301)
                self.assertIs(answer["value"], False)
                self.assertEqual(answer["status"], "unresolved")
                self.assertEqual(answer["unknown"], [{"id": "w", "field": "ready"}])
                self.assertEqual(set(answer["trace"][0]["evidence"]), {"operation", "observation", "field"})
            terms.reverse()
