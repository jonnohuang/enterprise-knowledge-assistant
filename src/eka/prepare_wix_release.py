"""Stage a topical WixQA support subset from the official pinned MIT release."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from .ingest import canonical_json
from .portfolio_scale import _normalize, _read_review, _sha, _validate_record
from .safety import screen
from .source_inventory import WIX, _balanced, official_wix_candidates

_ACTION = re.compile(r"\b(?:click|select|choose|open|settings|go to|you can|follow|step)\b", re.I)
_EXCLUDE = re.compile(
    r"https?://|</?[a-z][^>]*>|\b(?:support ticket transcript|customer chat)\b", re.I
)
_CASE = {
    "ai": "AI",
    "api": "API",
    "cms": "CMS",
    "dns": "DNS",
    "faq": "FAQ",
    "https": "HTTPS",
    "seo": "SEO",
    "ssl": "SSL",
    "url": "URL",
    "wix": "Wix",
}
_PRODUCTS = {
    "accounts": "Wix",
    "bookings": "Wix Bookings",
    "commerce": "Wix Commerce",
    "content": "Wix Content",
    "design": "Wix Editor and Studio",
    "domains": "Wix Domains",
    "integrations": "Wix Integrations",
    "marketing": "Wix Marketing",
}


def _title(slug):
    text = " ".join(_CASE.get(word, word) for word in slug.split("-"))
    return text[:1].upper() + text[1:]


def _candidate(row, item):
    body = row["contents"]
    if (
        not 350 <= len(body) <= 3200
        or _EXCLUDE.search(body)
        or not _ACTION.search(body)
        or hashlib.sha256(body.encode()).hexdigest() != item["snapshot_hashes"][0]
    ):
        return None
    slug = item["source_id"].removesuffix(".md")
    title = _title(slug)
    topic = item["topic_hint"]
    readable = re.sub(r"(?<=[a-z])\.(?=[A-Z])", ". ", body)
    readable = re.sub(r"\b(Important|Note|Tip):(?=\S)", r"\1: ", readable)
    content = _normalize(f"# {title}\n\n{readable}")
    if screen(content):
        return None
    key = f"wixqa-{slug}"
    # The stable source slug may exceed the existing corpus identifier limit.
    if len(key) > 64:
        key = key[:53].rstrip("-") + "-" + _sha(slug)[:10]
    words = title.split()
    topics = [topic.capitalize(), " ".join(words[: min(10, len(words))])]
    record = {
        "dataset": WIX,
        "revision": item["revision"],
        "source_id": item["source_id"],
        "upstream_id": item["upstream_id"],
        "source_url": row["url"],
        "source_hashes": item["snapshot_hashes"],
        "document_id": key,
        "path": f"wixqa/{key}.md",
        "sha256": _sha(content),
        "title": title,
        "product": _PRODUCTS[topic],
        "topics": topics,
        "versions": [],
        "rights": "Wix.com AI Research MIT-licensed help-center article. Whitespace normalized and title added.",
        "privacy": "reviewed-public-facts",
        "representation": "licensed-text",
        "visibility": "public",
        "provider_review": None,
    }
    _validate_record(record)
    return record, content


def prepare(snapshot, seed_review, seed_sources, output, target=243):
    if not 1 <= target <= 300 or output.exists() or output.is_symlink():
        raise ValueError("Choose a fresh output and up to 300 additional Wix notes")
    approved = _read_review(seed_review)
    seen = {row["source_id"] for row in approved["records"] if row["dataset"] == WIX}
    inventory, _ = official_wix_candidates(snapshot, [])
    candidates = {row["upstream_id"]: row for row in inventory if row["source_id"] not in seen}
    prepared = {}
    with snapshot.open(encoding="utf-8") as docs:
        for line in docs:
            row = json.loads(line)
            if (item := candidates.get(str(row["id"]))) and (result := _candidate(row, item)):
                prepared[item["upstream_id"]] = result
    selected = _balanced((candidates[key] for key in prepared), target)
    if not selected:
        raise ValueError("No Wix documentation passed release review preparation")
    output.mkdir(mode=0o700)
    for row in approved["records"]:
        source = _normalize((seed_sources / row["path"]).read_text(encoding="utf-8"))
        if _sha(source) != row["sha256"] or screen(source):
            raise ValueError("Seed source did not match the reviewed manifest")
        destination = output / row["path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(source, encoding="utf-8")
    (output / "wixqa").mkdir()
    for item in selected:
        record, content = prepared[item["upstream_id"]]
        (output / record["path"]).write_text(content, encoding="utf-8")
        approved["records"].append(record)
    approved["review"] = (
        "WixQA official MIT knowledge articles screened and checked against the pinned object plus existing reviewed seed notes."
    )
    (output / "review.json").write_text(canonical_json(approved) + "\n", encoding="utf-8")
    return len(selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("seed_review", type=Path)
    parser.add_argument("seed_sources", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--target", type=int, default=243)
    args = parser.parse_args()
    try:
        count = prepare(
            args.snapshot, args.seed_review, args.seed_sources, args.output, args.target
        )
    except OSError, ValueError, KeyError:
        parser.error("Unable to prepare reviewed Wix material from the pinned source")
    print(f"Prepared {count} public documentation notes for release review")


if __name__ == "__main__":
    main()
