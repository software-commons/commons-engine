"""Adaptive decisions over finite states, independent of labels and user interfaces."""

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from sys import float_info, maxsize

from .algorithms import active, dependency_order, require


@dataclass(frozen=True)
class Question:
    """Each required predicate and at least one declared alternative must hold."""

    options: frozenset[str]
    complexity: int = 1
    required: Mapping[str, frozenset[str]] = field(default_factory=dict)
    alternatives: Mapping[str, frozenset[str]] = field(default_factory=dict)


def _valid(value):
    return type(value) in (int, float) and 0 <= value <= float_info.max


def _validate(questions, answers):
    require(isinstance(questions, Mapping) and isinstance(answers, Mapping)
            and answers.keys() <= questions.keys(), "unknown answer or invalid question map")
    graph = {}
    for key, q in questions.items():
        require(isinstance(key, str) and key and isinstance(q, Question)
                and type(q.complexity) is int and 1 <= q.complexity <= maxsize
                and isinstance(q.options, (set, frozenset)) and q.options
                and all(isinstance(option, str) and option for option in q.options)
                and isinstance(q.required, Mapping) and isinstance(q.alternatives, Mapping),
                f"invalid question: {key}")
        if key in answers:
            require(isinstance(answers[key], str) and answers[key] in q.options,
                    f"invalid answer: {key}")
        graph[key] = q.required.keys() | q.alternatives.keys()
        require(all(isinstance(dep, str) for dep in graph[key]), f"invalid prerequisite: {key}")
    order = dependency_order(graph)
    for key, q in questions.items():
        for group in (q.required, q.alternatives):
            for dep, states in group.items():
                require(isinstance(states, (set, frozenset)) and states <= questions[dep].options,
                        f"invalid prerequisite states for {key} from {dep}")
    return order


def _enablers(target, questions, possible, eligible, budget):
    """Union of the eligible ancestors on complete, jointly feasible paths."""
    # Branch on one alternative per node. Intersect restrictions even when a
    # shared parent has already been expanded. Its own predicates are invariant.
    stack = [((target,), {}, frozenset())]
    result = set()
    while stack:
        pending, choices, seen = stack.pop()
        if not pending:
            result.update(eligible.intersection(seen))
            continue
        require(next(budget, None) is not None, "question activation search limit exceeded")
        key, pending = pending[-1], pending[:-1]
        if key in seen:
            stack.append((pending, choices, seen))
            continue
        q = questions[key]
        seen = seen | {key}
        narrowed = dict(choices)
        for parent, states in q.required.items():
            narrowed[parent] = narrowed.get(parent, possible[parent]) & states
            if not narrowed[parent]:
                break
            pending += (parent,)
        else:
            if not q.alternatives:
                stack.append((pending, narrowed, seen))
            for parent, states in q.alternatives.items():
                allowed = narrowed.get(parent, possible[parent]) & states
                if allowed:
                    stack.append((pending + (parent,), {**narrowed, parent: allowed}, seen))
    result.discard(target)
    return result


def choose_question(questions: Mapping[str, Question], answers: Mapping[str, str],
                    score: Callable[[str], float | None], *, unlock_weight: float,
                    difficulty_weight: float, proximity: float,
                    split: Callable[[tuple[str, ...]], Mapping[str, float]] | None = None,
                    search_limit: int = 65536) -> tuple[str, float] | None:
    """Select a useful applicable question. No predicate is inferred from a score.

    Answers are fixed, including inactive ones that could become applicable.
    The adapter supplies direct discrimination per unanswered question, with
    None or zero meaning no signal. The split callback can resolve close ties.
    """
    require(_valid(unlock_weight) and unlock_weight <= 1 and _valid(difficulty_weight)
            and _valid(proximity) and 0 < proximity <= 1, "invalid adaptive weights")
    require(type(search_limit) is int and search_limit >= 1, "invalid activation search limit")
    states, possible, eligible = {}, {}, set()
    for key in _validate(questions, answers):
        q = questions[key]
        possible[key] = frozenset((answers[key],)) if key in answers else q.options
        if active(q.required, q.alternatives, states):
            if key in answers:
                states[key] = answers[key]
            else:
                eligible.add(key)
    if not eligible:
        return None
    scores = dict.fromkeys(eligible, 0.0)
    budget = iter(range(search_limit))
    for key in sorted(questions.keys() - answers.keys()):
        q = questions[key]
        parents = (_enablers(key, questions, possible, eligible, budget)
                   if unlock_weight and (q.required or q.alternatives) else ())
        if key not in eligible and not parents:
            continue
        value = score(key)
        if value is None:
            continue
        require(_valid(value), f"invalid question score: {key}")
        if key in eligible:
            scores[key] = max(scores[key], value)
        for parent in parents:
            cost = 1 + difficulty_weight * (questions[parent].complexity - 1)
            require(_valid(cost), "question cost exceeds numeric range")
            scores[parent] = max(scores[parent], unlock_weight * value / cost)
    best = max(scores.values())
    if not best:
        return None
    near = [key for key in eligible if scores[key] > 0 and scores[key] >= proximity * best]
    simplest = min(questions[key].complexity for key in near)
    choices = tuple(sorted(key for key in near if questions[key].complexity == simplest))
    signals = split(choices) if split and len(choices) > 1 else {}
    require(isinstance(signals, Mapping) and all(key in choices and _valid(value)
                                                for key, value in signals.items()),
            "invalid question split")
    key = min(choices, key=lambda item: (-signals.get(item, 0), -scores[item], item))
    return key, scores[key]


def matching_groups(matches: Mapping[str, set[str]]) -> tuple[list[str], list[tuple[list[str], int]]]:
    """Explain an empty intersection using observed groups, without a powerset search.

    Return one inclusion-minimal joint gap among individually possible filters
    and the maximal nonempty subsets with their exact support counts. An empty
    filter still belongs to the request. A full match needs no fallback.
    """
    require(isinstance(matches, Mapping)
            and all(isinstance(key, str) and isinstance(ids, (set, frozenset))
                    and all(isinstance(item, str) for item in ids) for key, ids in matches.items()),
            "invalid match sets")
    joint = sorted(key for key, ids in matches.items() if ids)
    if joint and not matches[joint[0]].intersection(*(matches[key] for key in joint[1:])):
        for key in tuple(joint):
            other = [matches[k] for k in joint if k != key]
            if other and not other[0].intersection(*other[1:]):
                joint.remove(key)
    else:
        joint = []
    by_id = {}
    for key in sorted(matches):
        for item in matches[key]:
            by_id.setdefault(item, []).append(key)
    counts = Counter(map(tuple, by_id.values()))
    covered, groups = [], []
    for keys in sorted(counts, key=lambda group: (-len(group), group)):
        if len(keys) == len(matches):
            return [], []
        group = set(keys)
        if not any(group <= existing for existing in covered):
            covered.append(group)
            groups.append((list(keys), counts[keys]))
    return joint, groups
