"""Add unmodified Open Liberty documentation passages from pinned files."""

import argparse
import json
import re
from pathlib import Path

from .ingest import canonical_json
from .portfolio_scale import _normalize, _read_review, _sha, _validate_record
from .safety import screen
from .source_inventory import LIBERTY, LIBERTY_COMMIT, LIBERTY_PAGE, object_sha

_MARKUP = re.compile(
    r"(?:https?://|\{[^}]*\}|(?:xref|link|include|image):|^\s*[=\[.*:\-+/|])", re.M
)
_SUPPORT = re.compile(
    r"\b(?:configure|feature|property|default|deploy|enable|monitor|start|log|client|server|runtime|application)\w*\b",
    re.I,
)
_TOPICS = {
    "Observability": "logging|metrics|telemetry|tracing|health|diagnostics|monitoring|troubleshoot",
    "Deployment": "deploy|spring|container|openshift|kubernetes|cloud|batch",
    "Runtime configuration": "config|server|runtime|jvm|java|library|classloader|feature",
    "Applications and messaging": "application|microservice|rest|messaging|jms|web|data|persistence",
    "Identity and access": "identity|authentication|authorization|security|certificate|tls|oidc|sso|ldap",
}


def _passages(text):
    lines = text.splitlines()
    groups = []
    start = 0
    for end, line in enumerate([*lines, ""]):
        if line.strip():
            continue
        if start < end:
            body = "\n".join(lines[start:end])
            if (
                120 <= len(body) <= 1000
                and body[0].isalpha()
                and body[-1] in ".?"
                and _SUPPORT.search(body)
                and not _MARKUP.search(body)
                and screen(body) is None
            ):
                groups.append((start + 1, end, body))
        start = end + 1
    return groups[:3]


def _record(entry, text):
    slug = Path(entry["path"]).stem.lower()
    words = slug.replace("-", " ").replace("_", " ")
    title = next((line[2:] for line in text.splitlines() if line.startswith("= ")), words)
    if _MARKUP.search(title) or screen(title):
        title = words.capitalize()
    excerpt = _passages(text)
    if not excerpt:
        return None
    body = _normalize(
        f"# {title}\n\n"
        + "\n\n".join(
            f"## Source lines {start} to {end}\n\n{chunk}" for start, end, chunk in excerpt
        )
    )
    if screen(body):
        return None
    attribution = next(
        (
            line.removeprefix("// ").strip()
            for line in text.splitlines()[:18]
            if line.lower().startswith("// copyright")
        ),
        "Open Liberty project documentation contributors",
    )
    topics = [label for label, pattern in _TOPICS.items() if re.search(pattern, words)]
    record = {
        "dataset": LIBERTY,
        "revision": LIBERTY_COMMIT,
        "source_id": entry["path"],
        "source_url": f"https://github.com/OpenLiberty/docs/blob/{LIBERTY_COMMIT}/{entry['path']}",
        "document_id": f"liberty-{slug.replace('_', '-')}",
        "path": f"liberty/{slug}.md",
        "source_hashes": [entry["sha"]],
        "sha256": _sha(body),
        "product": "Open Liberty",
        "title": title,
        "topics": [*(topics or ["Open Liberty support"]), title[:140]],
        "versions": [],
        "rights": "Open Liberty documentation CC BY-ND 4.0. Separate unmodified excerpts with original attribution.",
        "privacy": "reviewed-public-facts",
        "representation": "licensed-text",
        "visibility": "public",
        "provider_review": None,
        "attribution": attribution,
        "source_lines": [[start, end] for start, end, _ in excerpt],
    }
    try:
        _validate_record(record)
    except ValueError:
        return None
    return record, body


def acquire_records(tree, cache):
    contents = json.loads(tree.read_text(encoding="utf-8"))
    if contents["sha"] != LIBERTY_COMMIT or contents["truncated"] is not False:
        raise ValueError("Open Liberty tree does not match the pinned snapshot")
    submitted, selected = 0, []
    identities, bodies = set(), set()
    for row in contents["tree"]:
        if not (
            row["type"] == "blob"
            and row["mode"] == "100644"
            and LIBERTY_PAGE.fullmatch(row["path"])
            and 600 <= row["size"] <= 48_000
        ):
            continue
        submitted += 1
        source = cache / row["path"]
        raw = source.read_bytes()
        if len(raw) != row["size"] or object_sha("blob", raw) != row["sha"]:
            raise ValueError("Open Liberty file did not match its pinned blob")
        if (note := _record(row, raw.decode())) is None:
            continue
        record, body = note
        fingerprint = _sha(" ".join(body.split("\n", 1)[1].casefold().split()))
        if record["document_id"] not in identities and fingerprint not in bodies:
            selected.append(note)
            identities.add(record["document_id"])
            bodies.add(fingerprint)
    return submitted, selected


def append(tree, cache, prepared):
    review = prepared / "review.json"
    existing = _read_review(review)
    if (prepared / "liberty").exists() or any(
        row["dataset"] == LIBERTY for row in existing["records"]
    ):
        raise ValueError("Prepare a fresh review directory before adding Open Liberty")
    submitted, notes = acquire_records(tree, cache)
    if not notes:
        raise ValueError("No Open Liberty passages met the review filters")
    (prepared / "liberty").mkdir()
    for row, content in notes:
        (prepared / row["path"]).write_text(content, encoding="utf-8")
        existing["records"].append(row)
    existing["review"] = (
        "Pinned WixQA and Open Liberty public support material scoped by source rights, plus original EKA seed summaries."
    )
    review.write_text(canonical_json(existing) + "\n", encoding="utf-8")
    return submitted, len(notes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("prepared", type=Path)
    args = parser.parse_args()
    try:
        screened, selected = append(args.tree, args.cache, args.prepared)
    except OSError, ValueError, KeyError:
        parser.error("Unable to prepare Open Liberty sources from the pinned files")
    print(f"Prepared {selected} Open Liberty support notes from {screened} pinned source files")


if __name__ == "__main__":
    main()
