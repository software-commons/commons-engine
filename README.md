# Commons Engine

Commons Engine 1.2.2 interprets Software Commons 1.0 knowledge documents locally. It needs Python 3.11 or later and has no third-party runtime dependencies. See the [Software Commons knowledge architecture](https://github.com/software-commons/.github/blob/main/docs/KNOWLEDGE_ARCHITECTURE.md) for project scope.

The Python distribution, results and approval receipts use version `1.2.2`. This patch preserves the 1.0 document contract. It rejects repeated value options and abbreviated long options on the command line. See the [compatibility notes](releases/1.2.2/README.md) before migrating. Keep earlier interpreters and their original approvals for replay. An approval naming any other reader is incompatible.

## Install from a wheel

Download `software_commons_engine-1.2.2-py3-none-any.whl` from [GitHub Releases](https://github.com/software-commons/commons-engine/releases/tag/v1.2.2). Obtain the [expected digest](releases/1.2.2/SHA256SUMS) from the protected source revision you trust. Place both files in an empty directory. In a fresh Python environment run these commands there. Stop if verification fails.

```sh
python -I -c "from hashlib import sha256; from pathlib import Path; w = Path('software_commons_engine-1.2.2-py3-none-any.whl'); raise SystemExit(Path('SHA256SUMS').read_text('ascii').split() != [sha256(w.read_bytes()).hexdigest(), w.name])"
python -I -m pip install --no-index --no-deps ./software_commons_engine-1.2.2-py3-none-any.whl
python -I -m commons_engine --version
```

Expect `1.2.2`. Try the [installed examples](#run-the-installed-examples-offline) without a checkout. Package verification does not approve a dataset.

## Try an example

From a clean checkout, run these commands without installing anything.

```sh
python -m commons_engine examples/observatories.json
python -m commons_engine examples/observatories.json eligible --input '{"id":"w","minimum":300}'
python -m commons_engine examples/manuscripts.json card --input '{"id":"m1","note":true,"loose":false}'
python -m unittest discover -v
```

The first example describes the available operations. The second includes a station at the exact elevation threshold. The third composes a shelf card. Both fixtures are synthetic. All three commands work offline. Use `--input -` to read one UTF-8 JSON object from stdin. The CLI accepts up to one MiB of input including whitespace and rejects oversized requests before interpretation. Standard output contains a JSON result. Invalid inputs exit 1, usage errors exit 2 and unsupported operations exit 3.

Spell out each option. Supply each of `--input`, `--sha256`, `--receipt`, `--receipt-sha256` and `--replay-at` at most once. Repeating one, even with an identical value, ends the command with status 2 before any operation runs. Keep a single trusted digest per input.

Omitting the operation requests discovery. Passing an empty name returns an unsupported operation error. The API limit is one MiB of compact UTF-8 JSON, excluding the line feed that canonical encoding adds for hashing. The CLI also counts every byte supplied by the caller.

## Build from source

Build with `python -m pip wheel --no-deps . -w dist` in a clean build environment. With setuptools 80.9.0 and wheel 0.45.1 preinstalled add `--no-build-isolation --no-index` for an offline build. Set `SOURCE_DATE_EPOCH=1704067200` and use the exact build versions from CI for byte comparison. Install with `python -m pip install --no-index --find-links dist software-commons-engine==1.2.2`. Record the wheel hash, Git commit, interpreter version and dataset hash. This repository does not publish packages automatically.

## Run the installed examples offline

After installation, run the following from outside the checkout. The wheel includes both synthetic documents, so this needs no network or separate download.

```python
from importlib.resources import as_file, files
from commons_engine import Engine

examples = files("commons_engine").joinpath("examples")
with as_file(examples.joinpath("observatories.json")) as path:
    index = Engine.open(path)
assert index.run("eligible", id="w", minimum=300)["value"] is True
answer = index.run("eligible", id="e", minimum=300)
assert answer["status"] == "unresolved" and answer["value"] is None
with as_file(examples.joinpath("manuscripts.json")) as path:
    card = Engine.open(path).run("card", id="m1", note=True, loose=False)
print(card["value"]["text"])
```

The card prints `SKETCHES` and `Bound` on separate lines. These examples have no release approval. Run `python -m pip show -f software-commons-engine` to locate the installed `ATTRIBUTION.md`, `LICENSE`, `NOTICE` and `DATA-LICENSE`. Apache-2.0 covers the interpreter and tests. CC BY 4.0 covers the original examples and documentation, including this description. Credit [Software Commons Commons Engine contributors](https://github.com/software-commons/commons-engine) and retain the License Index credit in `NOTICE`.

From the checkout root you can also open the same document by relative path.

```python
from commons_engine import Engine

index = Engine.open("examples/observatories.json")
assert index.describe()["operations"]["eligible"]["output"] == "boolean"
answer = index.run("eligible", id="e", minimum=300)
assert answer["status"] == "unresolved" and answer["value"] is None
print(answer["unknown"], answer["identity"])
```

## Public interface

Use `describe()["operations"][name]["fields"]` for the display order of a comparison. Canonical JSON sorts object keys, so iterating over the decoded keys can change that order. Dependency queries visit the requested record's prerequisites in sorted depth-first order and return each dependency once, before any record that needs it.

For historical replay the returned `identity.approval.replay_at` is a UTC timestamp ending in `Z`. You can supply it unchanged as `--replay-at` with the same receipt and independently established pin. A replay cannot establish current eligibility.

Version 1.1 validates evidence by direct membership, retaining the 1.0 contract and its historical reader. An approved document that declares attachments must be opened from the complete package. Version 1.1 rejects executable ZIP modes, links, reserved paths, file and directory collisions, and executable filename extensions. Treat all data as inert even after verification.

Use `engine, files = Engine.open_product(path)` when a domain adapter needs the exact verified bytes. It takes the same pins as `Engine.open` and returns a mapping of relative names to bytes after the entire package has passed validation. This retains all attachments in memory. Prefer `open` for common operations alone.

- `Engine(document)` validates and detaches an in-memory JSON model. `Engine.open(path)` takes a directory containing `knowledge.json`, a JSON file or a ZIP and verifies declared attachment bytes. Supply `sha256=` for an exact canonical document pin, `approval=` for a separately authorized decision and `references=(other,)` for pinned external indexes. Use `attachment(name, bytes)` to check each attachment consumed later.
- `describe()` reports domain schema, capabilities, input types, result profiles, coverage and immutable identities. `run(name, **inputs)` returns a value, explanations, status, evidence trace, unresolved fields and the digests for the operation and its inputs. Missing and extra inputs are rejected. Raw retrieval preserves original observations. A missing comparison or unresolved condition is never a negative result. Use `DataError` for validation failures and `UnsupportedOperation` for capability negotiation.
- `encode`, `digest`, `parse`, `read_package` and `package_bytes` implement canonical UTF-8 JSON, SHA-256 and reproducible offline packaging. JSON documents are limited to 128 MiB. Attachment data is limited to 1 GiB. No package code is loaded. See [the contract](https://github.com/software-commons/.github/blob/main/docs/standards/INTERPRETATION_1.md) and the [data examples](examples/).
- `Approval(raw_receipt, expected_sha256=trusted_pin)` verifies a locally trusted release decision. The host obtains the digest from its independently authorized, current release list and removes withdrawn entries. A file that accompanies an index cannot establish trust on its own. No approval means unqualified output. A replay with explicit `replay_at="2026-01-01T00:00:00Z"` produces historical results only. Retain the original interpreter, receipt, dependencies and request. Current evaluation checks the clock on every call.
- `discover(paths, dataset=name, edition=version, approvals={document_sha256: approval})` returns matching approved engines by edition. Omitting the edition lists eligible choices. No implicit update, directory scanning, networking or fallback occurs. Conflicting bytes for one edition fail closed.

## Adaptive operations for adapters

Version 1.2 adds two pure Python operations in [commons_engine.adaptive](commons_engine/adaptive.py). The document contract and supported operation identifiers stay at 1.0. Neither operation accepts executable instructions from data.

```python
from commons_engine.adaptive import Question, choose_question, matching_groups

options = frozenset({"yes", "no"})
graph = {"bound": Question(options),
         "gilt": Question(options, required={"bound": {"yes"}})}
choice = choose_question(graph, {}, {"gilt": 4}.get, unlock_weight=0.5,
                         difficulty_weight=0.2, proximity=0.95)
assert choice == ("bound", 2)
gap, groups = matching_groups({"gilt": {"a"}, "map": {"b", "c"}})
assert gap == ["gilt", "map"] and groups == [(["gilt"], 1), (["map"], 2)]
```

Use a finite set of strings for each question. Every required parent and one parent from a nonempty alternatives map must match. Inactive answers remain fixed when exploring future branches. An unanswered prerequisite earns credit only if a complete path to a useful question can satisfy all restrictions together. The engine takes the greater of the direct score and the strongest reachable score scaled by `unlock_weight / (1 + difficulty_weight * (complexity - 1))`. A score of zero or `None` has no direct signal. No signal anywhere returns `None`. For scores within the chosen fraction of the best, prefer lower complexity, then larger optional split, larger score and finally the first identifier in lexical order. The host supplies the scoring callbacks. Exceeding the activation search limit (65,536 steps by default) raises `DataError` without selecting a partial result.

`matching_groups` takes filter identifiers mapped to matching record IDs. It reports one inclusion-minimal conflicting combination of individually satisfiable filters and each maximal supported subset with an exact count. Include an empty set for a filter with no observed matches. A full match returns two empty lists. The algorithm considers observed combinations only. Neither operation establishes domain truth or qualification.

## Extensions and maintenance

Use a new operation definition when the existing vocabulary suffices. For specialized semantics ship an independently reviewed adapter with the owning index. It calls [the shared algorithms](commons_engine/algorithms.py) for identity, search, scope, multiset comparison, prerequisites, dependency closure, ties, ranking, adaptive discrimination and literal substitution. Pass domain weights and labels explicitly. Never import a module or execute a pattern named by an untrusted package. A new primitive needs a versioned capability, positive and adverse tests in distinct domains, and shared contract review. Historical readers remain pinned.

Follow [Software Commons contribution guidance](https://github.com/software-commons/.github/blob/main/CONTRIBUTING.md). Propose focused PRs, run the full matrix and document compatibility. Review release inputs before tagging a protected revision. Use a new major version for incompatible interfaces, a minor version for compatible capabilities, and a patch for corrections with regression tests. Verify old artifacts separately. An engine release confers no certification on an index. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
