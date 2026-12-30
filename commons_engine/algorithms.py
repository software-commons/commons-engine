"""Deterministic building blocks for indexed data and domain adapters."""

from collections import Counter, deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import TypeVar

T = TypeVar("T")


class DataError(ValueError):
    """Invalid or incompatible data, input or artifact."""


class UnsupportedOperation(DataError):
    """The dataset or engine does not provide a requested operation."""


def require(condition, message):
    if not condition:
        raise DataError(message)


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DataError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def search(rows: Iterable[T], query: str, *, names: Callable[[T], Iterable[str]],
           order: Callable[[T], tuple]) -> list[T]:
    """Match a literal Unicode substring, preserving every ambiguous match."""
    needle = query.casefold()
    matches = (row for row in rows if any(needle in term.casefold() for term in names(row)))
    return sorted(matches, key=order)


def resolve(rows: Iterable[T], query: str, *, identity: Callable[[T], str],
            aliases: Callable[[T], Iterable[str]]) -> T:
    rows = tuple(rows)
    direct = [item for item in rows if identity(item) == query]
    key = query.casefold()
    matches = direct or [item for item in rows if any(key == name.casefold() for name in aliases(item))]
    require(matches, f"unknown identifier: {query!r}")
    require(len(matches) == 1, f"ambiguous identifier: {query!r}")
    return matches[0]


def dependency_order(graph: Mapping[str, Iterable[str]], *, start: str | None = None) -> list[str]:
    """Visit a sorted DAG in postorder, optionally just the subtree at start."""
    adj = {key: sorted(set(edges)) for key, edges in graph.items()}
    result, pending, done = [], set(), set()
    for root in sorted(adj) if start is None else (start,):
        require(root in adj, f"unknown dependency root {root}")
        if root in done:
            continue
        pending.add(root)
        stack = [(root, iter(adj[root]))]
        while stack:
            node, children = stack[-1]
            try:
                child = next(children)
            except StopIteration:
                stack.pop()
                pending.remove(node)
                done.add(node)
                result.append(node)
                continue
            require(child in adj, f"unknown dependency {child} from {node}")
            require(child not in pending, f"cyclic dependency at {child}")
            if child not in done:
                pending.add(child)
                stack.append((child, iter(adj[child])))
    return result


def blocked_by(graph, unavailable):
    """Remove all transitive dependents of unavailable prerequisites."""
    incoming = {}
    for owner, deps in graph.items():
        for dep in deps:
            incoming.setdefault(dep, []).append(owner)
    blocked = set(unavailable)
    queue = deque(blocked)
    while queue:
        for owner in incoming.get(queue.popleft(), ()):
            if owner not in blocked:
                blocked.add(owner)
                queue.append(owner)
    return blocked


def active(required, alternatives, answers, *, matches=None):
    """All required predicates and, if declared, at least one alternative."""
    def satisfied(pair):
        key, choices = pair
        value = answers.get(key)
        return value in choices if matches is None else matches(key, value, choices)

    return all(map(satisfied, required.items())) and (
        not alternatives or any(map(satisfied, alternatives.items())))


def matches_all(conditions, decisions):
    return all(key in decisions and decisions[key] == target for key, target in conditions)


def scope_test(constraints, values):
    """Keep missing context separate from a contradicted condition."""
    missing = []
    contradicted = False
    for key, expected in constraints.items():
        if key not in values or values[key] is None:
            missing.append(key)
        elif type(values[key]) is not type(expected) or values[key] != expected:
            contradicted = True
    if contradicted:
        return False, tuple(sorted(missing))
    return (None, tuple(sorted(missing))) if missing else (True, ())


def tied_leaders(ranked: Sequence[T], score: Callable[[T], tuple]) -> list[T]:
    """Use the score before applying any display order."""
    if not ranked:
        return []
    best = score(ranked[0])
    return [item for item in ranked if score(item) == best]


def score_tuple(row, criteria):
    """Apply a validated sequence of (attribute, signed weight) criteria."""
    return tuple(row[key] * weight for key, weight in criteria)


def question_score(states, *, scoped, separation, complexity, unresolved,
                   missing_weight, scoped_weight, singleton_weight, difficulty_weight):
    """Expected discrimination across resolved responses, unknowns and scoped cases."""
    total_pairs = max(1, len(states) * (len(states) - 1) / 2)
    counts = Counter(state for state in states if state is not None)
    known = sum(counts.values())
    unknown = len(states) - known - scoped
    require(unknown >= 0 and scoped >= 0 and complexity >= 1, "invalid question population")
    groups = [(state, n, unresolved.isdisjoint(state)) for state, n in counts.items()]
    distinct = sum(n * m for i, (left, n, full) in enumerate(groups)
                   for right, m, other_full in groups[i + 1:]
                   if (full and other_full)
                   or any(a != b and a not in unresolved and b not in unresolved
                          for a, b in zip(left, right, strict=True)))
    scoped_signal = scoped * (len(states) - 1) / 2 + singleton_weight * scoped
    information = (distinct + separation + missing_weight * (known * unknown)
                   + scoped_weight * scoped_signal) / total_pairs
    if information <= 0:
        return None
    return {"score": information / (1 + difficulty_weight * (complexity - 1)),
            "information": information, "known_candidates": known,
            "unknown_candidates": unknown, "distinct_known_states": len(counts),
            "complexity": complexity, "scoped_candidates": scoped}


def compare_observations(left, right, normalizations, labels):
    """Compare scoped tuples as multisets, computing expensive views only on demand."""
    if not left or not right:
        return labels["empty" if not left and not right else "missing"]
    if {v[0] for v in left} != {v[0] for v in right}:
        return labels["value"]
    if Counter(v[:2] for v in left) != Counter(v[:2] for v in right):
        return labels["scope"]
    if Counter(left) == Counter(right):
        return labels["equal"]
    for mode, label in labels["views"]:
        if type(mode) is int:
            a, b = [[v[:mode] for v in side] for side in (left, right)]
        else:
            a, b = normalizations(mode)
        if Counter(a) == Counter(b):
            return label
    return labels["other"]


def substitute(text, pattern, variables):
    """Single-pass literal substitution. Inserted text is never evaluated."""
    return pattern.sub(lambda match: variables[match.group(1)], text)
