"""Run or inspect a local index without loading code from the dataset."""

import argparse
from pathlib import Path
import sys

from . import Approval, DataError, Engine, UnsupportedOperation, VERSION, encode, parse


_INPUT_LIMIT = 1024 * 1024


class _Once(argparse.Action):
    """Reject a second value before opening a file or reading stdin."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            raise argparse.ArgumentError(self, "supply only once")
        setattr(namespace, self.dest, values)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="commons-engine", description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("package", type=Path)
    parser.add_argument("operation", nargs="?", help="omit to describe declared operations")
    parser.add_argument("--input", action=_Once, help="JSON input object or - for stdin")
    parser.add_argument("--sha256", action=_Once, help="pin the canonical knowledge document")
    parser.add_argument("--receipt", action=_Once, type=Path)
    parser.add_argument("--receipt-sha256", action=_Once, help="independent digest from the trusted release list")
    parser.add_argument("--replay-at", action=_Once, help="historical UTC timestamp with a pinned receipt")
    args = parser.parse_args(argv)
    if args.input is None:
        args.input = "{}"
    if (args.receipt is None) != (args.receipt_sha256 is None) or (args.replay_at is not None and args.receipt is None):
        parser.error("approval requires both --receipt and --receipt-sha256")
    try:
        approval = Approval(args.receipt.read_bytes(), expected_sha256=args.receipt_sha256,
                            replay_at=args.replay_at) if args.receipt else None
        engine = Engine.open(args.package, sha256=args.sha256, approval=approval)
        raw = sys.stdin.buffer.read(_INPUT_LIMIT + 1) if args.input == "-" else args.input.encode()
        if len(raw) > _INPUT_LIMIT:
            raise DataError("operation input exceeds the one MiB limit")
        request = parse(raw)
        if not isinstance(request, dict):
            raise DataError("expected an input object")
        if args.operation is None and request:
            raise DataError("inputs require a named operation")
        answer = engine.describe() if args.operation is None else engine.run(args.operation, **request)
        sys.stdout.buffer.write(encode(answer))
        return 0
    except (DataError, OSError) as exc:
        sys.stderr.buffer.write(encode({"error": str(exc), "kind": type(exc).__name__}))
        return 3 if isinstance(exc, UnsupportedOperation) else 1


if __name__ == "__main__":
    raise SystemExit(main())
