# Commons Engine

Commons Engine 1.1.1 interprets Software Commons 1.0 knowledge documents locally. It needs Python 3.11 or later and has no third-party runtime dependencies. An index supplies domain vocabulary, evidence and declarative rules. The engine supplies the common operations. The caller controls presentation, trust, files and other effects.

## Try an example

From a clean checkout, run these commands without installing anything.

```sh
python -m commons_engine examples/observatories.json
python -m commons_engine examples/observatories.json eligible --input '{"id":"w","minimum":300}'
python -m commons_engine examples/manuscripts.json card --input '{"id":"m1","note":true,"loose":false}'
python -m unittest discover -v
```

The first example describes the available operations. The second includes a station at the exact elevation threshold. The third composes a shelf card. Both fixtures are synthetic. All three commands work offline. Use `--input -` to read one UTF-8 JSON object from stdin. Standard output contains a JSON result. Invalid inputs exit 1, usage errors exit 2 and unsupported operations exit 3.

## Install and pin

Build with `python -m pip wheel --no-deps . -w dist` in a clean build environment. With setuptools and wheel preinstalled add `--no-build-isolation --no-index` for an offline build. Set `SOURCE_DATE_EPOCH=1704067200` and use the exact build versions from CI for byte comparison. Install with `python -m pip install --no-index --find-links dist software-commons-engine==1.1.1`. Record the wheel hash, Git commit, interpreter version and dataset hash. This repository does not publish packages automatically.

```python
from commons_engine import Engine

index = Engine.open("examples/observatories.json")
assert index.describe()["operations"]["eligible"]["output"] == "boolean"
answer = index.run("eligible", id="e", minimum=300)
assert answer["status"] == "unresolved" and answer["value"] is None
print(answer["unknown"], answer["identity"])
```

## Public interface

Version 1.1 validates evidence by direct membership, retaining the 1.0 contract and its historical reader. An approved document that declares attachments must be opened from the complete package. Version 1.1 rejects executable ZIP modes, links, reserved paths, file and directory collisions, and executable filename extensions. Treat all data as inert even after verification.

Use `engine, files = Engine.open_product(path)` when a domain adapter needs the exact verified bytes. It takes the same pins as `Engine.open` and returns a mapping of relative names to bytes after the entire package has passed validation. This retains all attachments in memory. Prefer `open` for common operations alone.

- `Engine(document)` validates and detaches an in-memory JSON model. `Engine.open(path)` takes a directory containing `knowledge.json`, a JSON file or a ZIP and verifies declared attachment bytes. Supply `sha256=` for an exact canonical document pin, `approval=` for a separately authorized decision and `references=(other,)` for pinned external indexes. Use `attachment(name, bytes)` to check each attachment consumed later.
- `describe()` reports domain schema, capabilities, input types, result profiles, coverage and immutable identities. `run(name, **inputs)` returns a value, explanations, status, evidence trace, unresolved fields and the digests for the operation and its inputs. Missing and extra inputs are rejected. Raw retrieval preserves original observations. A missing comparison or unresolved condition is never a negative result. Use `DataError` for validation failures and `UnsupportedOperation` for capability negotiation.
- `encode`, `digest`, `parse`, `read_package` and `package_bytes` implement canonical UTF-8 JSON, SHA-256 and reproducible offline packaging. JSON documents are limited to 128 MiB. Attachment data is limited to 1 GiB. No package code is loaded. See [the contract](https://github.com/software-commons/.github/blob/main/docs/standards/INTERPRETATION_1.md) and the [data examples](examples/).
- `Approval(raw_receipt, expected_sha256=trusted_pin)` verifies a locally trusted release decision. The host obtains the digest from its independently authorized, current release list and removes withdrawn entries. A file that accompanies an index cannot establish trust on its own. No approval means unqualified output. A replay with explicit `replay_at="2026-01-01T00:00:00Z"` produces historical results only. Retain the original interpreter, receipt, dependencies and request. Current evaluation checks the clock on every call.
- `discover(paths, dataset=name, edition=version, approvals={document_sha256: approval})` returns matching approved engines by edition. Omitting the edition lists eligible choices. No implicit update, directory scanning, networking or fallback occurs. Conflicting bytes for one edition fail closed.

## Extensions and maintenance

Use a new operation definition when the existing vocabulary suffices. For specialized semantics ship an independently reviewed adapter with the owning index. It calls [the shared algorithms](commons_engine/algorithms.py) for identity, search, scope, multiset comparison, prerequisites, dependency closure, ties, ranking, adaptive discrimination and literal substitution. Pass domain weights and labels explicitly. Never import a module or execute a pattern named by an untrusted package. A new primitive needs a versioned capability, positive and adverse tests in distinct domains, and shared contract review. Historical readers remain pinned.

Follow [Software Commons contribution guidance](https://github.com/software-commons/.github/blob/main/CONTRIBUTING.md). Propose focused PRs, run the full matrix and document compatibility. Review release inputs before tagging a protected revision. Use a new major version for incompatible interfaces, a minor version for compatible capabilities, and a patch for corrections with regression tests. Verify old artifacts separately. An engine release confers no certification on an index. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
