# Commons Engine 1.2.2

This patch retains the Software Commons 1.0 document contract and the
Python API. See the [installation guide](../../README.md) and the
[reference wheel digest](SHA256SUMS).

## Upgrading from 1.2.1

In the earlier CLI, a repeated value option silently replaced the first
value. For example, a wrapper could pass a document pin and a second
copy of the option could override it. This version rejects repeated
input, document digest, receipt, receipt digest and replay time options.
It also requires full option names. A single option may still use a space
or an equals sign. To read from stdin, pass `--input -` once.

An argument error returns status 2 with no query result. Fix the command
at its source. Keep separate pinned requests separate. Recomputing a
digest on the same input cannot establish that the input was authorized.

The reader version in results and compatible approval receipts is now
`1.2.2`. A decision for another version remains incompatible. Preserve
the [previous reader](../1.2.1/README.md), its own receipt and its
original trusted pins for historical replay. No decision transfers.

## Reproduce the wheel

Use Windows with CPython 3.13.5, pip 25.1.1, setuptools 80.9.0 and
wheel 0.45.1. Set `SOURCE_DATE_EPOCH=1704067200` and run
`python -I -m pip wheel --no-index --no-build-isolation --no-deps . -w dist`
in a clean checkout. Compare against the protected digest. Other
platforms may differ in ZIP metadata. CI builds twice on each platform
and checks the installed package.
