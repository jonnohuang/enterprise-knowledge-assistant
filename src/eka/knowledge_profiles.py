"""Build and load separately versioned local GitLab and Wix knowledge snapshots."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from .corpus import _prepare
from .embeddings import OfflineEmbedding
from .ingest import canonical_json, digest, directory, open_manifest
from .knowledge import EMPLOYEE, WIX, KnowledgeEngine, Profile, index_input_digest
from .portfolio_scale import (
    _WIX_NOTICE,
    _manifest_entry,
    _read_review,
    _reviewed_text,
    _validate_record,
)
from .retrieval import VectorStore
from .safety import screen
from .source_inventory import WIX as WIX_DATASET

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "data/corrective"
GITLAB_REVISION = "b14f73c44aabb89ca74fc038da39e45374da2914"
GITLAB_REPOSITORY = "https://gitlab.com/gitlab-com/content-sites/handbook"
GITLAB_LICENSE = "CC BY-SA 4.0"
GITLAB_ATTRIBUTION = "GitLab and Handbook contributors"
GITLAB_LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
WIX_SOURCE = "https://huggingface.co/datasets/Wix/WixQA"
SOURCE_NOTICES = (
    "EKA is an independent portfolio demonstration. GitLab and Wix do not endorse it.\n\n"
    f"GitLab Handbook content by {GITLAB_ATTRIBUTION}, revision {GITLAB_REVISION}.\n"
    f"Handbook license: {GITLAB_LICENSE} ({GITLAB_LICENSE_URL}).\n"
    f"Handbook usage: {GITLAB_REPOSITORY}/blob/{GITLAB_REVISION}/"
    "content/handbook/about/handbook-usage.md\n"
    f"Repository MIT notice: {GITLAB_REPOSITORY}/blob/{GITLAB_REVISION}/LICENSE\n"
    "Handbook excerpts are adapted to omit selected content and normalize Markdown. "
    "Shared adaptations covered by ShareAlike are licensed under CC BY-SA 4.0. "
    "The EKA application code is separate from those adaptations.\n\n"
    f"{_WIX_NOTICE}"
)
NOTICES = SOURCE_NOTICES + "\nThis mode processes questions locally.\n"


def public_notices(provider):
    return SOURCE_NOTICES + (
        f"\n\nWith explicit consent, the private browser sends the question and eligible "
        f"public excerpts to {provider} under the approved processing scope.\n"
    )


SCENARIOS = (
    {
        "id": EMPLOYEE,
        "title": "Employee Knowledge Assistant",
        "description": "Ask about GitLab's public handbook for US employees and applicable global guidance. Unofficial EKA demo.",
        "source": "GitLab public handbook",
        "source_url": f"{GITLAB_REPOSITORY}/tree/{GITLAB_REVISION}/content/handbook",
        "placeholder": "How do I request time off?",
        "questions": [
            {"label": "Company and products", "question": "What does GitLab sell?"},
            {"label": "Time off", "question": "How do I log vacation days?"},
            {"label": "Expenses", "question": "What if I lost a receipt for a business expense?"},
            {"label": "Equipment", "question": "Where do I request a replacement laptop?"},
        ],
    },
    {
        "id": WIX,
        "title": "Wix Customer Support",
        "description": "Ask what Wix offers, how to find a feature, or how Wix Stores shipping works.",
        "source": "WixQA help center snapshot",
        "source_url": WIX_SOURCE,
        "placeholder": "Ask a Wix question",
        "questions": [
            {"label": "What is Wix?", "question": "What is Wix?"},
            {
                "label": "Online bookings",
                "question": "Can I let people book appointments on a Wix site?",
            },
            {"label": "Shopping and shipping", "question": "Can I get free shipping at checkout?"},
            {"label": "Domains", "question": "How do I check Wix A and CNAME lookups?"},
        ],
    },
)

_LINK = re.compile(r"!?\[([^\]\n]*)\]\([^\n]*?\)|\[([^\]\n]+)\]\[[^\]\n]*\]")
_CONTACT = re.compile(
    r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b|(?<!\w)@[a-zA-Z][\w.-]{1,38}\b|"
    r"(?<![\w.])(?:\+?1[ .-]?)?(?:\(\d{3}\)[ .-]?|\d{3}[ .-])\d{3}[ .-]\d{4}\b"
)
_URL = re.compile(r"https?://[^\s<>\])]+|<[^>]+>")
_FOREIGN_SECTION = re.compile(
    r"(?i)^#+\s*(?:(?:gitlab )?(?:canada|canadian|australia|australian|germany|german|"
    r"france|french|ireland|uk|united kingdom|netherlands|belgium|new zealand|japan|"
    r"korea|singapore|india|china|sweden|italy|spain|s[ãa]o paulo)\b|"
    r"(?:deprecated|archived|outdated|retired|superseded)\b)"
)
_US_SCOPE = re.compile(r"(?i)(?:inc-benefits-us|united.states|\bu\.?s\.? employees\b)")
_DATE = re.compile(
    r"(?i)\b(?:effective|as of|last updated|revised|expires|superseded)\s*(?:on\s+|[:—-]\s*)?"
    r"((?:\d{4}-\d{2}-\d{2})|(?:[A-Z][a-z]{2,8}\s+\d{1,2},?\s+\d{4}))\b"
)
_UNREVIEWED = re.compile(
    r"(?i)<!--|{{[<%]|^\s*\[\^[^\]]+\]:|all rights reserved|"
    r"(?:copyright|©)\s*\d{4}|reproduced (?:from|with permission)|"
    r"can be quoted from|"
    r"^\s*(?:author|written by|quoted from|guest post|maintainer|presented by)\s*:"
)
_HEADING = re.compile(r"^\s*(#{1,6}) (.+)")
_WORD = re.compile(r"\b\w+\b")
_POSTDATED = re.compile(r"(?i)^\s*#+\s*(?:upcoming|planned|future)\b")


def _sha(blob):
    return hashlib.sha256(blob).hexdigest()


def _safe_markdown(raw):
    """Keep reviewed page structure and source line numbers while removing excluded material."""
    lines = raw.splitlines()
    front = 0
    title = ""
    if lines and lines[0].strip() == "---":
        front = next((i + 1 for i in range(1, len(lines)) if lines[i].strip() == "---"), len(lines))
        for line in lines[:front]:
            if line.startswith("title:"):
                title = line.removeprefix("title:").strip().strip("\x22\x27")
                break
    title = " ".join(title.split())
    if not title or len(title) > 160 or not title.isprintable() or screen(title):
        return "", ""
    if re.search(
        r"(?im)^\s*(?:redirect_to|redirectTo|draft):\s*(?:true|https?://|/)|"
        r"^title:\s*['\x22]?(?:deprecated|archive|sunset)\b",
        "\n".join(lines[:front]),
    ):
        return "", ""
    output = [""] * len(lines)
    excluded_level = None
    tool_fence = None
    block = []

    def flush():
        if block:
            text = "\n".join(line for _, line in block)
            if not screen(text) and not _UNREVIEWED.search(text) and len(_WORD.findall(text)) >= 4:
                for number, line in block:
                    output[number] = line
            block.clear()

    for number, original in enumerate(lines[front:], front):
        fence = re.match(r"^\s*(`{3,}|~{3,})", original)
        if fence:
            flush()
            marker = fence[1][0]
            if tool_fence is None:
                tool_fence = marker
            elif tool_fence == marker:
                tool_fence = None
            continue
        if tool_fence:
            continue
        if heading := _HEADING.match(original):
            flush()
            level = len(heading[1])
            if excluded_level is not None and level <= excluded_level:
                excluded_level = None
            if _FOREIGN_SECTION.match(original) or _POSTDATED.match(original):
                excluded_level = excluded_level or level
            if excluded_level is not None:
                continue
        elif excluded_level is not None or original.lstrip().startswith((">", "![")):
            flush()
            continue
        if not original.strip():
            flush()
            continue
        if _UNREVIEWED.search(original):
            flush()
            continue
        clean = _LINK.sub(lambda match: match[1] or match[2] or "", original)
        clean = _URL.sub("", _CONTACT.sub("[contact omitted]", clean)).rstrip()
        if heading:
            if screen(clean):
                excluded_level = len(heading[1])
            else:
                output[number] = clean
        elif clean.strip():
            block.append((number, clean))
    flush()
    text = "\n".join(output).rstrip() + "\n"
    substantive = "\n".join(line for line in output if not _HEADING.match(line))
    return (title, text) if len(_WORD.findall(substantive)) >= 55 else ("", "")


def _record(doc_id, title, source_label, metadata):
    return {
        "document_id": doc_id,
        "tenant_id": "harbor-lab",
        "path": f"{doc_id}.md",
        "title": title,
        "source_label": source_label,
        "firmware": [],
        "state": "active",
        "visibility": {"scope": "tenant"},
    }, metadata


def _git_show(repository, spec):
    return subprocess.run(
        ["git", "-C", str(repository), "show", spec],
        check=True,
        capture_output=True,
        env={"PATH": "/usr/bin:/bin", "GIT_NO_LAZY_FETCH": "1"},
    ).stdout


def _gitlab(root, repository):
    prefix = "content/handbook/"
    manifest, sources = [], {}
    for line in (INVENTORY / "gitlab-selection.tsv").read_text(encoding="utf-8").splitlines():
        category, relative = line.split("\t")
        path = f"{prefix}{relative}"
        blob = _git_show(repository, f"{GITLAB_REVISION}:{path}")
        raw = blob.decode("utf-8")
        title, text = _safe_markdown(raw)
        if not title:
            continue
        identifier = "gitlab-" + digest(path)[:20]
        source = {
            "path": path,
            "url": f"{GITLAB_REPOSITORY}/blob/{GITLAB_REVISION}/{path}",
            "revision": GITLAB_REVISION,
            "source_sha256": _sha(blob),
            "content_sha256": _sha(text.encode()),
            "category": category,
            "attribution": GITLAB_ATTRIBUTION,
            "license": GITLAB_LICENSE,
            "license_url": GITLAB_LICENSE_URL,
            "scope": "us-employee" if _US_SCOPE.search(relative + " " + title) else "global",
            "worker": "employee" if category in {"rewards", "people-time"} else "unspecified",
            "employer": "GitLab",
            "policy_dates": sorted(set(_DATE.findall(text))),
            "modifications": "Selected public text. Removed links, contact details and excluded blocks. Original line positions retained.",
            "provider_tiers": [],
        }
        entry, sources[identifier] = _record(identifier, title, "GitLab public handbook", source)
        entry["chunking"] = "paragraphs-v1"
        (root / entry["path"]).write_text(text, encoding="utf-8")
        manifest.append(entry)
    (root / "UPSTREAM-MIT-LICENSE").write_bytes(_git_show(repository, f"{GITLAB_REVISION}:LICENSE"))
    (root / "ATTRIBUTION.txt").write_text(NOTICES, encoding="utf-8")
    return manifest, sources


def _wix(root):
    base = ROOT / "data/portfolio-scale/expanded"
    manifest, sources = [], {}
    with directory(base.parts[1:]) as source_fd:
        for row in _read_review(base / "review.json")["records"]:
            if row["dataset"] != WIX_DATASET:
                continue
            _validate_record(row)
            entry = _manifest_entry(row)
            # Reuse the previous published path, version, and chunk identities.
            entry["path"] = f"docs/{entry['document_id']}.md"
            target = root / entry["path"]
            target.parent.mkdir(exist_ok=True, parents=True)
            text = _reviewed_text(source_fd, row)
            target.write_text(text, encoding="utf-8")
            identifier = row["document_id"]
            sources[identifier] = {
                "path": row["path"],
                "url": row["source_url"],
                "revision": row["revision"],
                "content_sha256": row["sha256"],
                "license": "MIT",
                "attribution": "Wix.com AI Research",
                "scope": "public",
                "intent": "merchant" if re.search(r"shipping|delivery|freight", identifier) else "",
                "provider_tiers": [],
            }
            manifest.append(entry)
    if len(manifest) != 250:
        raise ValueError("Corrective Wix must retain all 250 previously reviewed articles")
    additions = INVENTORY / "wix"
    for row in json.loads((additions / "sources.json").read_text(encoding="utf-8")):
        identifier = row["document_id"]
        source = {
            **row,
            "license": "MIT",
            "scope": "public",
            "attribution": "Wix.com AI Research",
            "provider_tiers": [],
        }
        entry, sources[identifier] = _record(identifier, row["title"], WIX_DATASET, source)
        if _sha((additions / entry["path"]).read_bytes()) != row["content_sha256"]:
            raise ValueError("Wix addition differs from its reviewed source")
        shutil.copyfile(additions / entry["path"], root / entry["path"])
        manifest.append(entry)
    return manifest, sources


def _materialize(root, create, name, lock):
    root.mkdir(mode=0o700)
    manifest, sources = create(root)
    revision = f"{name}-" + digest(sources)[:20]
    (root / "manifest.json").write_text(
        canonical_json({"revision": revision, "documents": manifest}) + "\n", encoding="utf-8"
    )
    inputs = []
    records = []
    with open_manifest(root) as (root_fd, _, entries):
        for entry in entries:
            identifier = entry["document_id"]
            source = sources[identifier]
            version, _, _, chunks = _prepare(root_fd, entry)
            source["version"] = version
            hashes = []
            for chunk in chunks:
                text_hash = digest(chunk["text"])
                hashes.append(
                    [chunk["chunk_id"], chunk["start_line"], chunk["end_line"], text_hash]
                )
                inputs.append((chunk["chunk_id"], canonical_json(entry["visibility"]), text_hash))
            # Titles and policy metadata stay in the locally generated GitLab profile.
            records.append(
                {
                    "document_id": identifier,
                    "path": source["path"],
                    "revision": source["revision"],
                    "version": version,
                    "content_sha256": source["content_sha256"],
                    "source_sha256": source.get("source_sha256"),
                    "scope": source["scope"],
                    "category": source.get("category"),
                    "chunks": hashes,
                }
            )
    profile_index = {
        "revision": revision,
        "documents": len(manifest),
        "chunks": len(inputs),
        "input_digest": digest(sorted(inputs)),
        "records": sorted(records, key=lambda row: row["document_id"]),
    }
    if lock is not None and profile_index != lock:
        raise ValueError(f"{name} differs from the versioned corpus and chunk lock")
    embedding = OfflineEmbedding()
    with VectorStore(root / "knowledge.db") as store:
        generation = store.publish(root, expected_generation=store.generation)
        store.build_index(embedding, expected_generation=generation)
        if index_input_digest(store.index_document_inputs()) != profile_index["input_digest"]:
            raise ValueError("Index input mismatch")
    (root / "sources.json").write_text(canonical_json(sources) + "\n", encoding="utf-8")
    return profile_index


def build_profiles(repository, output, *, expected):
    """Publish both profiles to a fresh location only after both builds have succeeded."""
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new output directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".knowledge-") as temp:
        stage = Path(temp) / "profile-release"
        stage.mkdir(mode=0o700)
        lock = {
            EMPLOYEE: _materialize(
                stage / EMPLOYEE,
                lambda root: _gitlab(root, repository),
                EMPLOYEE,
                None if expected is None else expected[EMPLOYEE],
            ),
            WIX: _materialize(stage / WIX, _wix, WIX, None if expected is None else expected[WIX]),
        }
        stage.rename(output)
    return lock


def load_profiles(path):
    expected = json.loads((INVENTORY / "profiles.lock.json").read_text(encoding="utf-8"))
    profiles = {}
    for name in (EMPLOYEE, WIX):
        root = path / name
        with (root / "sources.json").open(encoding="utf-8") as handle:
            sources = json.load(handle)
        # Scope/provenance metadata is bound through the profile revision as well as chunk inputs.
        source_base = {
            key: {k: v for k, v in val.items() if k != "version"} for key, val in sources.items()
        }
        if (
            f"{name}-" + digest(source_base)[:20] != expected[name]["revision"]
            or any(source["provider_tiers"] for source in sources.values())
            or {key: row["version"] for key, row in sources.items()}
            != {row["document_id"]: row["version"] for row in expected[name]["records"]}
        ):
            raise ValueError("Local knowledge profile metadata differs from the reviewed release")
        profiles[name] = Profile(
            name, root / "knowledge.db", sources, expected[name]["input_digest"]
        )
    return profiles


def load_engine(path, *, recording=None, hosted=None, local_rag=None, public_generation=None):
    return KnowledgeEngine(
        load_profiles(path),
        recording=recording,
        hosted=hosted,
        local_rag=local_rag,
        public_generation=public_generation,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "handbook", type=Path, help="Local git repository containing the pinned revision"
    )
    parser.add_argument("output", type=Path, help="Fresh local output directory for both profiles")
    args = parser.parse_args()
    lock = json.loads((INVENTORY / "profiles.lock.json").read_text(encoding="utf-8"))
    build_profiles(args.handbook, args.output, expected=lock)
    for name, profile in lock.items():
        print(
            f"{name} {profile['revision']} {profile['documents']} documents / {profile['chunks']} passages"
        )
        if name == EMPLOYEE:
            print(dict(sorted(Counter(row["category"] for row in profile["records"]).items())))


if __name__ == "__main__":
    main()
