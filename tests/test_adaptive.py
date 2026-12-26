"""Independent finite-domain controls for adapter operations."""

from itertools import combinations, product
from unittest import TestCase

from commons_engine import DataError
from commons_engine.adaptive import Question, choose_question, matching_groups

YES, NO = frozenset({"y"}), frozenset({"n"})
BOTH = YES | NO


def choose(graph, answers, scores, **kwargs):
    return choose_question(graph, answers, scores.get, unlock_weight=0.4,
                           difficulty_weight=0.25, proximity=0.9, **kwargs)


class AdaptiveTests(TestCase):
    def test_shared_states_must_have_one_joint_witness(self):
        graph = {"observing": Question(BOTH, 3),
                 "day": Question(BOTH, required={"observing": YES}),
                 "night": Question(BOTH, required={"observing": NO}),
                 "detail": Question(BOTH, required={"day": YES, "night": NO})}
        self.assertIsNone(choose(graph, {}, {"detail": 10}))
        graph["detail"] = Question(BOTH, alternatives={"day": YES, "night": NO})
        self.assertEqual(choose(graph, {}, {"detail": 10}), ("observing", 4 / 1.5))
        self.assertEqual(choose(graph, {"observing": "y"}, {"detail": 10}), ("day", 4))
        self.assertIsNone(choose(graph, {"observing": "y", "day": "n"}, {"detail": 10}))
        self.assertEqual(choose(graph, {"observing": "n", "night": "n"}, {"detail": 10}),
                         ("detail", 10))

    def test_fixed_inactive_answer_and_constrained_alternative(self):
        graph = {"a": Question(BOTH), "b": Question(BOTH),
                 "c": Question(BOTH, required={"a": YES}),
                 "d": Question(BOTH, required={"a": NO}, alternatives={"b": YES, "c": YES})}
        # Although c has a saved yes, it can never satisfy d at the same time as a=no.
        self.assertIsNone(choose(graph, {"c": "y", "b": "n"}, {"d": 10}))
        self.assertEqual(choose(graph, {"c": "y"}, {"d": 10, "a": 2}), ("a", 4))
        self.assertEqual(choose(graph, {"a": "n", "c": "y"}, {"d": 10}), ("b", 4))

    def test_tie_order_score_and_lazy_split(self):
        graph = {"a": Question(BOTH), "b": Question(BOTH), "x": Question(BOTH, 2)}
        def split(keys):
            self.assertEqual(keys, ("a", "b"))
            return {"b": 2}
        self.assertEqual(choose(graph, {}, {"x": 10, "a": 9.1, "b": 9}, split=split), ("b", 9))
        self.assertEqual(choose(graph, {}, {"x": 10, "a": 9.1, "b": 8}, split=split), ("a", 9.1))
        self.assertEqual(choose(graph, {}, {"b": 9, "a": 9}), ("a", 9))
        self.assertIsNone(choose(graph, {}, {"b": 0}))

    def test_truth_table_independently_checks_every_possible_assignment(self):
        for p, q, r, s in product((YES, NO, BOTH), repeat=4):
            graph = {"x": Question(BOTH), "y": Question(BOTH, required={"x": p}),
                     "z": Question(BOTH, required={"x": q}),
                     "final": Question(BOTH, required={"y": r}, alternatives={"x": s, "z": YES})}
            for known in (None, "y", "n"):
                answers = {"y": known} if known else {}
                possible = any(x in p and y in r and (not known or y == known)
                               and (x in s or (x in q and z == "y"))
                               for x, y, z in product(BOTH, repeat=3))
                self.assertEqual(choose(graph, answers, {"final": 5}),
                                 ("x", 2) if possible else None)

    def test_late_alternatives_and_exhaustion(self):
        graph = {f"x{i:02}": Question(BOTH) for i in range(45)}
        graph["detail"] = Question(BOTH, alternatives=dict.fromkeys(graph, YES))
        self.assertEqual(choose(graph, {}, {"detail": 5}, split=lambda keys: {"x44": 1}),
                         ("x44", 2))
        with self.assertRaisesRegex(DataError, "search limit"):
            choose(graph, {}, {"detail": 5}, search_limit=3)

    def test_reject_bad_inputs(self):
        graph = {"x": Question(BOTH)}
        for questions, answers in (({"x": Question(BOTH, required={"x": YES})}, {}),
                                   ({"x": Question(BOTH, alternatives={"missing": YES})}, {}),
                                   ({"x": Question(BOTH), "y": Question(BOTH, required={"x": {"?"}})}, {}),
                                   ({"x": Question(BOTH, 0)}, {}), (graph, {"x": "?"}),
                                   (graph, {"y": "y"})):
            with self.assertRaises(DataError):
                choose(questions, answers, {})
        for bad in (True, -1, float("inf"), float("nan")):
            with self.assertRaises(DataError):
                choose(graph, {}, {"x": bad})
            with self.assertRaises(DataError):
                choose_question(graph, {}, {}.get, proximity=bad, unlock_weight=0, difficulty_weight=0)


class FilterTests(TestCase):
    def test_all_three_by_three_incidence_matrices(self):
        labels = "abc"
        records = set("123")
        for matrix in product((False, True), repeat=9):
            matches = {key: {id for j, id in enumerate(sorted(records)) if matrix[3*i+j]}
                       for i, key in enumerate(labels)}
            gap, groups = matching_groups(matches)
            def count(keys):
                return len(records.intersection(*(matches[key] for key in keys)))
            feasible = {cols: count(cols) for n in range(1, 4)
                        for cols in combinations(labels, n) if count(cols)}
            maximal = [(list(cols), n) for cols, n in feasible.items() if len(cols) < 3
                       and not any(set(cols) < set(other) for other in feasible)]
            self.assertEqual(groups, sorted(maximal, key=lambda p: (-len(p[0]), p[0])))
            self.assertEqual(bool(gap), not count([k for k in labels if matches[k]]))
            if gap:
                self.assertTrue(all(matches[key] for key in gap))
                self.assertEqual(count(gap), 0)
                for key in gap:
                    self.assertGreater(count(set(gap) - {key}), 0)
            self.assertEqual((gap, groups), matching_groups(dict(reversed(matches.items()))))

    def test_empty_filters_and_invalid_population(self):
        self.assertEqual(matching_groups({}), ([], []))
        self.assertEqual(matching_groups({"size": frozenset("ab"), "color": set()}),
                         ([], [(["size"], 2)]))
        with self.assertRaises(DataError):
            matching_groups({"x": "123"})
