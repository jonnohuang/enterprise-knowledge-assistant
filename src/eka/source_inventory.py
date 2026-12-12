"""Create a rights-review queue from pinned source metadata, outside the serving corpus."""

import argparse
import hashlib
import json
import re
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlsplit

from .ingest import canonical_json
from .safety import screen

WIX = "Wix/WixQA"
TECH = "nvidia/TechQA-RAG-Eval"
LIBERTY = "OpenLiberty/docs"
LIBERTY_COMMIT = "00579539f4a1ee4e28bb790447ed117f68bb30ce"
MQ = "ibm-messaging/mq-container"
MQ_COMMIT = "062334142d0784ea27fca92175167884264e732b"
MQ_BLOBS = {
    "docs/base-variants.md": "4907d9f282323ddff0efc622966a8fab2242d404",
    "docs/ifix.md": "c2382c65662b7b3c1158bf9f561ad0c01b6c8ad4",
    "docs/internals.md": "288aae7cd95ad8b97301de28c60a97c19953bdc8",
    "docs/troubleshooting.md": "3420eb8f268fba1335049997d993967ebf82670d",
    "docs/usage.md": "024658330387a1f0dc80d30b47a1691140e26403",
}
LIBERTY_PAGE = re.compile(
    r"modules/(?:ROOT/pages|reference/pages/(?:config|feature))/[A-Za-z0-9_-]+\.adoc\Z"
)
WIX_COMMIT = "d6c43383fb207c6ee30e79a60079f337f888d5ab"
TECH_COMMIT = "70b97dfa590ca8fcbfdd6b19373fa46c4eb44e8f"
WIX_UPSTREAM = "d662dc42479c14e202eccd832f8c4b66a035c4cc"
TECH_UPSTREAM = "0b5bbc84b7f07d6d09d063130e90b716d8d4a32a"
WIX_UPSTREAM_SHA256 = "46b852c60b85fb1828e7c6118bb56ba796eba99120a6b69c6b984c06e1c5e1fe"
WIX_UPSTREAM_BYTES = 53_743_863
WIX_TREE = "82d7651cd13ebaab0a40ebf0131808a0815bae04"
TECH_BLOB = "cb60dbfb37a3810dab50493035ffecd0cd862c25"
TECHNOTE = re.compile(r"swg[0-9]{8}\.txt\Z")
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{2,139}\.md\Z")
WIX_TOPICS = {
    "domains": "domain|dns|nameserver|ssl|certificate|cloudflare",
    "commerce": "store|product|checkout|shipping|inventory|order|payment|tax",
    "bookings": "booking|appointment|schedule|class",
    "design": "editor|layout|design|mobile|template|accessibility",
    "marketing": "seo|search|analytics|email|marketing",
    "content": "cms|collection|blog|page|menu|gallery|form|media",
    "accounts": "account|member|role|permissions|subscription|plan",
    "integrations": "velo|api|integration|automation|webhook",
}
TECH_TOPICS = {
    "atlas": "atlas",
    "middleware": "websphere|datapower|mq|message broker",
    "data": "db2|informix|mysql|database|oracle",
    "monitoring": "tivoli|itcam|monitoring|jazzsm",
    "content": "filenet|content manager|lotus|domino|notes client",
    "delivery": "rational|clearcase|clearquest|urban code|jenkins",
    "systems": "aix|power systems|system i|system x|storage|spectrum",
    "operations": "installation|configuration|logging|upgrade|troubleshooting",
}


def object_sha(kind, data):
    return hashlib.sha1(f"{kind} {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()


def _read(path, maximum):
    with path.open("rb") as source:
        data = source.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("Pinned inventory source exceeds its expected size")
    return data


def _topic(value, topics):
    return next(
        (name for name, terms in topics.items() if re.search(rf"\b(?:{terms})\b", value)), None
    )


def wix_candidates(path):
    tree = json.loads(_read(path, 3_000_000))
    entries = tree.get("tree", [])
    if (
        tree.get("sha") != WIX_TREE
        or tree.get("truncated") is not False
        or not entries
        or any(
            row["type"] != "blob"
            or row["mode"] != "100644"
            or "/" in row["path"]
            or not re.fullmatch("[0-9a-f]{40}", row["sha"])
            for row in entries
        )
    ):
        raise ValueError("Wix tree does not match the pinned flat snapshot")
    serialized = b"".join(
        f"100644 {row['path']}\0".encode() + bytes.fromhex(row["sha"])
        for row in sorted(entries, key=lambda row: row["path"].encode())
    )
    if object_sha("tree", serialized) != WIX_TREE:
        raise ValueError("Wix tree integrity check failed")
    eligible = []
    for row in entries:
        source_id = row["path"]
        label = source_id.removesuffix(".md").replace("-", " ")
        topic = _topic(label, WIX_TOPICS)
        if not SLUG.fullmatch(source_id) or not topic or screen(label):
            continue
        eligible.append(
            {
                "dataset": WIX,
                "revision": WIX_COMMIT,
                "source_id": source_id,
                "snapshot_hashes": [row["sha"]],
                "topic_hint": topic,
            }
        )
    return eligible, len(entries)


def official_wix_candidates(path, mirror):
    """Read only the pinned KB split and emit screened metadata for human review."""
    mirror_hashes = {row["source_id"]: row["snapshot_hashes"][0] for row in mirror}
    candidates = []
    slugs, bodies = set(), set()
    excluded = defaultdict(int)
    with path.open("rb") as source:
        stamp = hashlib.sha256()
        count = 0
        for block in iter(lambda: source.read(1 << 20), b""):
            count += len(block)
            if count > WIX_UPSTREAM_BYTES:
                raise ValueError("Official Wix corpus exceeds its pinned size")
            stamp.update(block)
        if count != WIX_UPSTREAM_BYTES or stamp.hexdigest() != WIX_UPSTREAM_SHA256:
            raise ValueError("Official Wix corpus integrity check failed")
        source.seek(0)
        for line in source:
            row = json.loads(line)
            location = urlsplit(row["url"])
            source_id = location.path.removeprefix("/en/article/") + ".md"
            topic = _topic(source_id.removesuffix(".md").replace("-", " "), WIX_TOPICS)
            if (
                row["article_type"] != "article"
                or location.scheme != "https"
                or location.netloc != "support.wix.com"
                or not location.path.startswith("/en/article/")
                or not SLUG.fullmatch(source_id)
                or location.query
                or location.fragment
                or not topic
            ):
                excluded["outside_article_scope"] += 1
                continue
            body = row["contents"]
            upstream_id = str(row["id"])
            if (
                not 200 <= len(body) <= 24_000
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", upstream_id)
                or screen(f"{location.path} {body}")
                or re.search(r"(?im)^\s*(?:customer|agent|user|assistant)\s*:", body)
            ):
                excluded["length_or_screen"] += 1
                continue
            normalized = hashlib.sha256(" ".join(body.casefold().split()).encode()).hexdigest()
            if source_id in slugs or normalized in bodies:
                excluded["duplicate"] += 1
                continue
            slugs.add(source_id)
            bodies.add(normalized)
            encoded = body.encode()
            candidates.append(
                {
                    "dataset": WIX,
                    "revision": WIX_UPSTREAM,
                    "source_id": source_id,
                    "upstream_id": upstream_id,
                    "snapshot_hashes": [hashlib.sha256(encoded).hexdigest()],
                    "mirror_filename_match": source_id in mirror_hashes,
                    "mirror_body_match": object_sha("blob", encoded)
                    == mirror_hashes.get(source_id),
                    "topic_hint": topic,
                }
            )
    return candidates, dict(excluded)


def tech_candidates(path):
    blob = _read(path, 5_000_000)
    if object_sha("blob", blob) != TECH_BLOB:
        raise ValueError("NVIDIA train snapshot integrity check failed")
    contexts = defaultdict(set)
    topics = defaultdict(set)
    for row in json.loads(blob):
        for context in row["contexts"]:
            key = context["filename"]
            text = context["text"]
            contexts[key].add(hashlib.sha256(text.encode()).hexdigest())
            if topic := _topic(text.casefold(), TECH_TOPICS):
                topics[key].add(topic)
    eligible = []
    for key, hashes in contexts.items():
        if not TECHNOTE.fullmatch(key):
            continue
        eligible.append(
            {
                "dataset": TECH,
                "revision": TECH_COMMIT,
                "source_id": key,
                "snapshot_hashes": sorted(hashes),
                "topic_hint": min(topics[key], default="other"),
            }
        )
    return eligible, len(contexts)


def _balanced(rows, target):
    buckets = {}
    for row in sorted(rows, key=lambda row: hashlib.sha256(row["source_id"].encode()).digest()):
        buckets.setdefault(row["topic_hint"], deque()).append(row)
    chosen = []
    remaining = deque(buckets[topic] for topic in sorted(buckets))
    while remaining and len(chosen) < target:
        bucket = remaining.popleft()
        chosen.append(bucket.popleft())
        if bucket:
            remaining.append(bucket)
    return chosen


def inventory(wix, tech, target=250, *, wix_official=None):
    if not 1 <= target <= 1000:
        raise ValueError("Choose a per-dataset review-queue target of 1 to 1000")
    results = {}
    wix_rows, wix_count = wix_candidates(wix)
    excluded = None
    if wix_official is not None:
        wix_rows, excluded = official_wix_candidates(wix_official, wix_rows)
        wix_count = len(wix_rows) + sum(excluded.values())
    for dataset, (eligible, available) in (
        (WIX, (wix_rows, wix_count)),
        (TECH, tech_candidates(tech)),
    ):
        queue = _balanced(eligible, target)
        counts = defaultdict(int)
        for row in queue:
            counts[row["topic_hint"]] += 1
        results[dataset] = {
            "source_documents": available,
            "eligible_review_candidates": len(eligible),
            "topic_counts": dict(counts),
            "queue": queue,
        }
    if excluded is not None:
        results[WIX]["excluded_before_review"] = excluded
        results[WIX]["exact_mirror_body_matches"] = sum(
            row["mirror_body_match"] for row in wix_rows
        )
    return {"version": 1, "status": "rights-and-privacy-review-required", "datasets": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wix_tree", type=Path)
    parser.add_argument("tech_train", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--per-dataset", type=int, default=250)
    parser.add_argument("--wix-official", type=Path)
    args = parser.parse_args()
    try:
        result = inventory(
            args.wix_tree, args.tech_train, args.per_dataset, wix_official=args.wix_official
        )
        args.output.write_text(canonical_json(result) + "\n", encoding="utf-8")
    except KeyError, OSError, TypeError, ValueError:
        parser.error("Cannot build the review queue from the pinned snapshots")
    print(
        json.dumps(
            {
                key: {**{k: v for k, v in row.items() if k != "queue"}, "queued": len(row["queue"])}
                for key, row in result["datasets"].items()
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
