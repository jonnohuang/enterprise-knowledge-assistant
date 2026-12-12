"""Prepare a deterministic corpus snapshot from a trusted operator manifest."""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from bisect import bisect_right
from contextlib import contextmanager
from pathlib import Path

MAX_BYTES = 1 << 20
CHUNK_SIZE = 1200
OVERLAP = 150
FORMAT_VERSION = "eka-markdown-1"
DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*)|$)")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
FIRMWARE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}")
DOCUMENT_FIELDS = {
    "tenant_id",
    "document_id",
    "path",
    "title",
    "source_label",
    "firmware",
    "visibility",
    "state",
}


class IngestionError(ValueError):
    """The requested snapshot could not be prepared."""


def canonical_json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical_json(value).encode("ascii")).hexdigest()


@contextmanager
def directory(parts, parent=None):
    """Open each path component relative to an already opened directory."""
    fd = os.dup(parent) if parent is not None else os.open("/", DIRECTORY_FLAGS)
    try:
        for part in parts:
            child = os.open(part, DIRECTORY_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def read_utf8(root_fd, path):
    parts = path.split("/")
    try:
        with directory(parts[:-1], root_fd) as parent:
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as source:
                info = os.fstat(source.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise IngestionError("Corpus inputs must be single-link regular files")
                if info.st_size > MAX_BYTES:
                    raise IngestionError("Corpus input exceeds 1 MiB")
                data = source.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise IngestionError("Corpus input exceeds 1 MiB")
        return data.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise IngestionError("Cannot read a scoped UTF-8 corpus input") from exc


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise IngestionError("Duplicate manifest field")
        result[key] = value
    return result


def is_slug(value):
    return isinstance(value, str) and SLUG.fullmatch(value) is not None


def is_firmware(value):
    return isinstance(value, str) and FIRMWARE.fullmatch(value) is not None


def valid_list(values, validator):
    return (
        isinstance(values, list)
        and all(validator(value) for value in values)
        and len(values) == len(set(values))
    )


def label(value):
    return (
        isinstance(value, str)
        and 0 < len(value) <= 200
        and value == value.strip()
        and value.isprintable()
    )


def markdown_path(value):
    return (
        isinstance(value, str)
        and value.isprintable()
        and "\\" not in value
        and ":" not in value
        and all(part not in {"", ".", ".."} for part in value.split("/"))
        and value.endswith(".md")
    )


def validate_manifest(raw):
    try:
        manifest = json.loads(raw, object_pairs_hook=unique_keys)
    except (ValueError, RecursionError) as exc:
        raise IngestionError("Invalid manifest JSON") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.keys() != {"revision", "documents"}
        or not is_slug(manifest["revision"])
        or not isinstance(manifest["documents"], list)
        or not manifest["documents"]
    ):
        raise IngestionError("Invalid manifest envelope")

    identities = set()
    paths = set()
    for document in manifest["documents"]:
        if not isinstance(document, dict) or document.keys() - {"chunking"} != DOCUMENT_FIELDS:
            raise IngestionError("Invalid document fields")
        tenant, doc_id = document["tenant_id"], document["document_id"]
        path = document["path"]
        if (
            not is_slug(tenant)
            or not is_slug(doc_id)
            or not markdown_path(path)
            or not label(document["title"])
            or not label(document["source_label"])
            or not valid_list(document["firmware"], is_firmware)
            or document["state"] not in ("active", "superseded")
            or document.get("chunking", "characters-v1") not in ("characters-v1", "paragraphs-v1")
        ):
            raise IngestionError("Invalid document metadata")

        acl = document["visibility"]
        if not isinstance(acl, dict) or not (
            acl == {"scope": "tenant"}
            or (
                acl.keys() == {"scope", "groups"}
                and acl["scope"] == "groups"
                and acl["groups"]
                and valid_list(acl["groups"], is_slug)
            )
        ):
            raise IngestionError("Invalid visibility")
        identity = (tenant, doc_id)
        if identity in identities or path in paths:
            raise IngestionError("Duplicate document identity or path")
        identities.add(identity)
        paths.add(path)

        document["firmware"].sort()
        if acl["scope"] == "groups":
            acl["groups"].sort()

    return manifest["revision"], sorted(
        manifest["documents"], key=lambda doc: (doc["tenant_id"], doc["document_id"])
    )


def sections(text):
    """Yield heading paths, 1-based first body lines, and contiguous body lines."""
    headings = []
    lines = []
    first_line = 1
    fence = None
    for number, line in enumerate(text.split("\n"), 1):
        marker = FENCE.fullmatch(line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = None
        elif marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
        elif heading := HEADING.fullmatch(line):
            if lines:
                yield [name for _, name in headings], first_line, lines
            level = len(heading[1])
            while headings and headings[-1][0] >= level:
                headings.pop()
            name = (heading[2] or "").strip()
            name = "" if re.fullmatch(r"#+", name) else re.sub(r"[ \t]+#+$", "", name)
            headings.append((level, name))
            lines = []
            first_line = number + 1
            continue
        lines.append(line)
    if lines:
        yield [name for _, name in headings], first_line, lines


def chunks(text, identity, version_id, *, align_paragraphs=False):
    result = []
    for section, first_line, lines in sections(text):
        body = "\n".join(lines).rstrip()
        start = len(body) - len(body.lstrip())
        line_breaks = [match.start() for match in re.finditer("\n", body)]
        while start < len(body):
            end = min(start + CHUNK_SIZE, len(body))
            paragraph_end = body.rfind("\n\n", start + CHUNK_SIZE // 3, end)
            aligned = align_paragraphs and end < len(body) and paragraph_end >= 0
            if aligned:
                end = paragraph_end
            elif align_paragraphs and end < len(body):
                line_end = body.rfind("\n", start + CHUNK_SIZE // 2, end)
                if line_end >= 0:
                    end = line_end
            ordinal = len(result)
            result.append(
                {
                    "chunk_id": digest([*identity, version_id, FORMAT_VERSION, section, ordinal]),
                    "heading_path": section,
                    "start_line": first_line + bisect_right(line_breaks, start - 1),
                    "end_line": first_line + bisect_right(line_breaks, end - 2),
                    "text": body[start:end],
                    "ordinal": ordinal,
                }
            )
            if end == len(body):
                break
            start = end + 2 if aligned else end - OVERLAP
            if align_paragraphs:
                while start < len(body) and body[start].isspace():
                    start += 1
    return result


@contextmanager
def open_manifest(root: Path):
    """Validate operator metadata before any document body is read."""
    root = root.absolute()
    if ".." in root.parts:
        raise IngestionError("Corpus root must use a direct path")
    try:
        with directory(root.parts[1:]) as root_fd:
            revision, manifest = validate_manifest(read_utf8(root_fd, "manifest.json"))
            yield root_fd, revision, manifest
    except OSError as exc:
        raise IngestionError("Cannot open the scoped corpus root") from exc


def prepare_document(root_fd, entry):
    text = read_utf8(root_fd, entry["path"]).replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip() or "\0" in text:
        raise IngestionError("Empty Markdown or NUL in document")
    content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    version_id = digest([FORMAT_VERSION, entry, content_hash])
    identity = (entry["tenant_id"], entry["document_id"])
    return {
        **entry,
        "content_hash": content_hash,
        "version_id": version_id,
        "chunks": (
            chunks(
                text,
                identity,
                version_id,
                align_paragraphs=entry.get("chunking") == "paragraphs-v1",
            )
            if entry["state"] == "active"
            else []
        ),
    }


def ingest(root: Path):
    """Return all validated records or raise without publishing any records."""
    with open_manifest(root) as (root_fd, revision, manifest):
        documents = [prepare_document(root_fd, entry) for entry in manifest]
    return {"format_version": FORMAT_VERSION, "manifest_revision": revision, "documents": documents}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="trusted directory containing manifest.json")
    args = parser.parse_args()
    try:
        snapshot = canonical_json(ingest(args.root))
    except IngestionError as exc:
        print(f"Ingestion failed: {exc}", file=sys.stderr)
        return 1
    print(snapshot)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
