"""Typed, closed expression language. Unknown values propagate through negation."""

from .algorithms import DataError, require

TYPES = {"boolean": bool, "integer": int, "string": str, "strings": list}
_LIMIT = 2**53 - 1


def type_of(value):
    for key, kind in TYPES.items():
        if type(value) is kind:
            if key == "strings":
                require(all(type(item) is str for item in value), "expected a string list")
            if key == "integer":
                require(abs(value) <= _LIMIT, "integer outside the portable range")
            return key
    raise DataError("expected a string, string list, boolean or integer")


def fields(obj, required, optional=(), *, at="definition"):
    require(isinstance(obj, dict), f"{at}: expected an object")
    missing = set(required) - obj.keys()
    extra = obj.keys() - set(required) - set(optional)
    require(not missing and not extra, f"{at}: missing {sorted(missing)}, unexpected {sorted(extra)}")


def names(items, at, *, allow_empty=False):
    require(isinstance(items, list) and (items or allow_empty)
            and all(isinstance(item, str) and item.strip() for item in items)
            and len(set(items)) == len(items), f"{at}: expected unique nonblank names")
    return items


def valid_type(name):
    require(isinstance(name, str) and name in TYPES, f"unsupported field type {name!r}")
    return name


def _boolean(operator, args):
    if operator == "not":
        return None if args[0] is None else not args[0]
    decisive = operator == "any"
    if decisive in args:
        return decisive
    return None if None in args else not decisive


def _consistent(args):
    """Reject an explicitly impossible conjunction of exact alternatives."""
    seen = {}
    for arg in args:
        if "eq" not in arg:
            continue
        left, right = arg["eq"]
        if "const" in left:
            left, right = right, left
        if ("field" in left or "input" in left) and "const" in right:
            key = next(iter(left.items()))
            require(seen.setdefault(key, right["const"]) == right["const"],
                    f"contradictory requirements on {key[1]}")


def infer(expr, schema, inputs, depth=0):
    require(depth <= 32, "condition nesting exceeds 32")
    require(type(expr) is dict and len(expr) == 1, "expected one expression operator")
    op, value = next(iter(expr.items()))
    if op == "const":
        return type_of(value)
    if op in {"field", "input"}:
        values = schema if op == "field" else inputs
        require(isinstance(value, str) and value in values, f"unknown {op} {value!r}")
        return values[value]
    require(op in {"not", "all", "any", "eq", "lt", "lte", "contains", "if",
                   "concat", "upper", "lower", "join"}, f"unsupported operator {op!r}")
    require(type(value) is list and 1 <= len(value) <= 256, f"{op}: expected 1..256 arguments")
    args = [infer(node, schema, inputs, depth + 1) for node in value]
    if op == "if":
        require(len(args) == 3 and args[0] == "boolean" and args[1] == args[2],
                "if requires a boolean and two equally typed alternatives")
        return args[1]
    if op in {"all", "any", "not"}:
        require(all(kind == "boolean" for kind in args) and (op != "not" or len(args) == 1),
                f"{op}: boolean arguments required")
        if op == "all":
            _consistent(value)
        return "boolean"
    if op in {"concat", "upper", "lower", "join"}:
        if op == "join":
            require(args == ["string", "strings"], "join requires a separator and a string list")
        else:
            require(all(t == "string" for t in args) and (op == "concat" or len(args) == 1),
                    f"{op}: string arguments required")
        return "string"
    require(len(args) == 2, f"{op}: expected two arguments")
    if op == "contains":
        require(args in (["strings", "string"], ["string", "string"]), "invalid contains operands")
    elif op == "eq":
        require(args[0] == args[1], "cannot compare different types")
    else:
        require(args == ["integer", "integer"], "ordered comparisons require integers")
    return "boolean"


def evaluate(expr, read, inputs):
    """Evaluate a previously type-checked tree. Read only the selected alternative."""
    op, value = next(iter(expr.items()))
    if op == "field":
        return read(value)
    if op == "input":
        return inputs[value]
    if op == "const":
        return value
    if op == "if":
        condition = evaluate(value[0], read, inputs)
        if condition is None:
            return None
        return evaluate(value[1 if condition else 2], read, inputs)
    args = [evaluate(node, read, inputs) for node in value]
    if op in {"all", "any", "not"}:
        return _boolean(op, args)
    if None in args:
        return None
    if op == "eq":
        return args[0] == args[1]
    if op == "lt":
        return args[0] < args[1]
    if op == "lte":
        return args[0] <= args[1]
    if op == "contains":
        return args[1] in args[0]
    if op == "concat":
        require(sum(map(len, args)) <= 4_194_304, "concatenation exceeds the operation limit")
        return "".join(args)
    if op == "join":
        size = sum(map(len, args[1])) + max(len(args[1]) - 1, 0) * len(args[0])
        require(size <= 4_194_304, "joined output exceeds the operation limit")
        return args[0].join(args[1])
    if op == "upper":
        return args[0].upper()
    if op == "lower":
        return args[0].lower()
    raise DataError(f"unsupported operator {op!r}")
