# Does a withheld answer mean the record exists?

No. A withheld answer can precede the lookup. If presence matters, check
the exact ID in the records of the same verified document separately.
Keep that observation distinct from the decision. Failure to match an
exact ID says nothing about a label or alias.

## Reading the Python result

In Commons Engine 1.2.1, [`Engine.run`](../commons_engine/runtime.py)
checks the operation name, argument names, types and encoded size before
evaluating the operation. A string can pass these checks even if it names
no record. The reader then checks the operation's own evidence.

| Operation evidence | Well-formed request for an absent or ambiguous record |
| --- | --- |
| Supported, provisional or policy | Lookup raises `DataError` |
| Conflicting | Value `null`, status `conflicting` |
| Unknown, refuted, withdrawn, insufficient or inapplicable | Value `null`, status `unresolved` |

The last two rows also apply to a present record. The trace contains
only operation evidence. An empty `unknown` list means no field gaps
were recorded. No fields were consulted. Neither an affirmative nor a
negative decision follows.

This differs from an available rule that encounters a withdrawn field.
For example, a station below a required altitude fails a conjunction
even when its readiness is unresolved. The result retains the readiness
gap alongside the false value. Check the status and trace before using
a value. These examples use no approval.

## Reproduce the distinction

Run the [synthetic tests](../tests/test_selector_order.py) from a clean
checkout with Python 3.11 or later.

```sh
python -B -m unittest -v tests.test_selector_order
```

The tests vary operation evidence across all nine profiles. Get, compare,
traverse, dependencies, rule and compose resolve individual records.
Search, filter and rank exercise the same argument and operation checks
without an individual record selector.

The [Capability Index counterexamples](https://github.com/software-commons/capability-index/blob/bab9b35589e120977ef2d9234a73587fdb86355d/research/README.md#two-open-counterexamples)
predicted rejection in all three missing-record cases. The withdrawn and
conflicting cases still disagree with that prediction. These tests record
the reader's behavior. The [common contract](https://github.com/software-commons/.github/blob/6f4a00c43d0fa31469294469ce9df0bf785f534f/docs/standards/INTERPRETATION_1.md#operation-profiles)
specifies input profiles and evidence handling but leaves this ordering
unspecified. Preserve the original reader pin when replaying a decision.
