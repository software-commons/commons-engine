# Commons Engine 1.2.1

This patch keeps the Software Commons 1.0 document contract and the existing public Python entry points. See [installation and examples](../../README.md) and the [wheel digest](SHA256SUMS).

## Compatibility with 1.2.0

- Omit the operation to discover capabilities. An empty string is an unsupported name. Supply a nonempty input object only with a named operation. The CLI counts all input bytes against its one MiB limit. The Python API measures the compact JSON encoding.
- To display comparisons in the order chosen by the rule author, read `describe()["operations"][name]["fields"]`. Object key order in canonical JSON can differ.
- Dependency lists follow sorted depth-first traversal from the requested record. Shared prerequisites occur once before records that need them.
- A failed scope check retains missing fields. Boolean and integer values remain distinct.
- Historical replay times use a trailing `Z` so the returned instant can be passed back to the reader. Historical status never authorizes a current decision.

Reader identity is exact. Keep the 1.2.0 or development wheel, document, inputs, time and independent receipt together to replay an older result. Do not edit receipt versions or substitute this wheel for a pinned dependency. A new decision must cover the actual 1.2.1 reader.

## Distribution

This software release includes two synthetic examples and no live knowledge selection. [Attribution and licenses](../../ATTRIBUTION.md) cover the individual components. The wheel contains the same notices and examples.

The reference wheel uses Windows, CPython 3.13.5, pip 25.1.1, setuptools 80.9.0, wheel 0.45.1 and `SOURCE_DATE_EPOCH=1704067200`. In a clean checkout with these build tools, run `python -I -m pip wheel --no-index --no-build-isolation --no-deps . -w dist`. For the reference environment, compare the result with `SHA256SUMS`. Builds on other platforms may use different ZIP metadata. Each CI job compares its own two builds and tests the installed package.

Check the digest against the trusted protected revision. A copy distributed alongside a download can detect an accidental mismatch but cannot independently establish its origin. Keep the release tag, commit, distribution digest and Python version with your application records.
