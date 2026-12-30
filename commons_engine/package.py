"""Bounded, offline I/O and independently pinned release decisions."""

from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import stat
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from .algorithms import DataError, require, unique_fields
from .expressions import fields

VERSION = "1.2.1-dev.2"
CONTRACT = "software-commons/1.0"
LIMIT = 128 * 1024 * 1024
MAX_ARCHIVE = 1024 * 1024 * 1024
_DIGEST = re.compile(r"[0-9a-f]{64}")
_MEMBER = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")


def digest(raw):
    return sha256(raw).hexdigest()


def is_digest(value):
    return type(value) is str and _DIGEST.fullmatch(value) is not None


def encode(value):
    try:
        return (json.dumps(value, ensure_ascii=False, allow_nan=False,
                           sort_keys=True, separators=(",", ":")) + "\n").encode()
    except (TypeError, UnicodeError, ValueError, RecursionError) as exc:
        raise DataError(f"invalid JSON value: {exc}") from exc


def _invalid(raw):
    raise DataError(f"expected a portable integer, received {raw!r}")


def parse(raw):
    require(isinstance(raw, bytes) and len(raw) <= LIMIT, "JSON input exceeds size limit")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields,
                           parse_float=_invalid, parse_constant=_invalid)
        # Reject lone surrogate escapes even if the outer bytes were valid.
        encode(value)
        return value
    except (ValueError, RecursionError, UnicodeError) as exc:
        raise DataError(f"invalid JSON: {exc}") from exc


def member(name):
    require(type(name) is str and _MEMBER.fullmatch(name) and not any(
        part in {".", ".."} or part.endswith(".") or re.fullmatch(
            r"(?i:con|aux|prn|nul|com[0-9]|lpt[0-9])(?:\..*)?", part)
        for part in name.split("/")), f"unsafe package member: {name!r}")
    require(PurePosixPath(name).suffix.casefold() not in {
        ".bat", ".cmd", ".com", ".dll", ".exe", ".js", ".lnk", ".msi", ".ps1",
        ".py", ".pyc", ".pyd", ".pyw", ".sh", ".so", ".vbs",
    }, f"executable package member: {name}")
    return name


def _members(doc):
    require(isinstance(doc, dict), "knowledge.json must be an object")
    files = doc.get("attachments", {})
    require(type(files) is dict and len(files) <= 10000, "invalid attachment manifest")
    seen = {"knowledge.json"}
    for name, expected in files.items():
        token = member(name).casefold()
        require(token not in seen and is_digest(expected), f"invalid or duplicate attachment: {name}")
        seen.add(token)
    for token in seen:
        require(not any(str(folder) in seen for folder in PurePosixPath(token).parents),
                f"attachment path collides with a file: {token}")
    return files


def _verify(doc, read, retain=None):
    total = 0
    for path, expected in _members(doc).items():
        data = read(path)
        total += len(data)
        require(total <= MAX_ARCHIVE, "attachments exceed package size limit")
        require(digest(data) == expected, f"attachment digest mismatch: {path}")
        if retain is not None:
            retain[path] = data


def _local_file(root, relative):
    current = root
    for part in PurePosixPath(relative).parts:
        current = current / part
        require(not current.is_symlink(), f"symbolic link in package: {relative}")
    require(current.resolve().is_relative_to(root) and current.is_file(), f"missing package file: {relative}")
    return current


def _bounded(path, limit):
    size = path.stat().st_size
    require(0 <= size <= limit, f"{path.name}: size limit exceeded")
    with path.open("rb") as stream:
        # Avoid a maximum-size allocation per small file on Windows. Read
        # one extra byte to detect growth without following an expanding input.
        raw = stream.read(size + 1)
    require(len(raw) == size, f"{path.name}: size changed while reading")
    return raw


def read_package(path):
    """Check every attachment and return just the document."""
    return _read(path)


def _read(path, retain=None):
    path = Path(path)
    try:
        if path.suffix.lower() != ".zip" or path.is_dir():
            file = path / "knowledge.json" if path.is_dir() else path
            root = file.parent.resolve()
            doc = parse(_bounded(_local_file(root, file.name), LIMIT))
            _verify(doc, lambda name: _bounded(_local_file(root, name), MAX_ARCHIVE), retain)
        else:
            require(path.stat().st_size <= MAX_ARCHIVE + LIMIT, "package size limit exceeded")
            with ZipFile(path) as archive:
                rows = archive.infolist()
                require(len(rows) <= 10001 and sum(i.file_size for i in rows) <= MAX_ARCHIVE + LIMIT,
                        "oversize package")
                require(all(i.compress_type in {ZIP_STORED, ZIP_DEFLATED}
                            and not (i.flag_bits & 1) for i in rows), "unsupported ZIP member")
                require(all(i.orig_filename == i.filename and not i.is_dir() and
                            (i.create_system != 3 or
                             (stat.S_IFMT(i.external_attr >> 16) in (0, stat.S_IFREG)
                              and not (i.external_attr >> 16) & 0o111))
                            for i in rows), "nonregular or executable ZIP member")
                require(len(archive.namelist()) == len(set(archive.namelist())),
                        "duplicate ZIP member")
                require("knowledge.json" in archive.namelist()
                        and archive.getinfo("knowledge.json").file_size <= LIMIT,
                        "missing or oversized knowledge.json")
                doc = parse(archive.read("knowledge.json"))
                require(set(archive.namelist()) == {"knowledge.json", *_members(doc)},
                        "missing or undeclared ZIP members")
                _verify(doc, archive.read, retain)
        return doc
    except (OSError, BadZipFile, EOFError, RuntimeError, KeyError) as exc:
        raise DataError(f"cannot read package {path}: {exc}") from exc


def package_bytes(document, attachments=None):
    """Create a deterministic ZIP without file-system or locale metadata."""
    attachments = attachments or {}
    require(set(_members(document)) == set(attachments), "attachment inventory mismatch")
    _verify(document, attachments.__getitem__)
    raw = encode(document)
    require(len(raw) <= LIMIT, "knowledge.json exceeds size limit")
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for key, payload in [("knowledge.json", raw), *sorted(attachments.items())]:
            info = ZipInfo(key, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, payload, compress_type=ZIP_STORED)
    return out.getvalue()


def _time(value):
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value),
            "expected UTC timestamp at second resolution")
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise DataError("invalid UTC date") from exc


class Approval:
    """A host-provided, externally approved receipt. Never discovered from the data."""

    def __init__(self, raw, *, expected_sha256, replay_at=None):
        require(is_digest(expected_sha256) and digest(raw) == expected_sha256,
                "untrusted release receipt")
        data = parse(raw)
        fields(data, ("status", "dataset", "edition", "document", "policy", "report",
                      "review", "engine", "from", "until", "evidence"), at="approval")
        require(data["status"] == "approved" and data["engine"] == VERSION
                and all(is_digest(data[k]) for k in ("document", "policy", "report", "review", "evidence")),
                "inactive, incomplete or incompatible release approval")
        self._data = data
        self._expected = expected_sha256
        self._replay = _time(replay_at) if replay_at is not None else None
        self._start, self._end = _time(data["from"]), _time(data["until"])
        self.check_time()

    def check_time(self):
        require(self._start <= (self._replay or datetime.now(timezone.utc)) < self._end,
                "approval outside validity interval")

    def match(self, document, fingerprint):
        data = self._data
        require((data["dataset"], data["edition"], data["document"]) ==
                (document["dataset"], document["edition"], fingerprint)
                and data["evidence"] == digest(encode(document["evidence"])),
                "approval does not cover this dataset and evidence inventory")
        self.check_time()
        return {"receipt": self._expected, "report": data["report"], "policy": data["policy"],
                "review": data["review"],
                "replay_at": self._replay.isoformat().removesuffix("+00:00") + "Z" if self._replay else None}
