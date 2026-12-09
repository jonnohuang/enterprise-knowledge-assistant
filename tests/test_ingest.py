import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from eka.ingest import MAX_BYTES, IngestionError, ingest

CORPUS = Path("data/synthetic/ag-100")


@pytest.fixture
def corpus(tmp_path):
    root = tmp_path.resolve() / "corpus"
    root.mkdir()
    (root / "manual.md").write_text("# Manual\n\n## Setup\nLine one.\nLine two.\n")
    (root / "other.md").write_text("Other preamble.\n")
    manifest = {
        "revision": "r1",
        "documents": [
            {
                "tenant_id": "tenant-a",
                "document_id": doc_id,
                "path": f"{doc_id}.md",
                "title": "Fixture",
                "source_label": "Synthetic",
                "firmware": ["2.3", "2.1"],
                "visibility": {"scope": "groups", "groups": ["support", "ops"]},
                "state": "active",
            }
            for doc_id in ("manual", "other")
        ],
    }
    write_manifest(root, manifest)
    return root, manifest


def write_manifest(root, manifest):
    (root / "manifest.json").write_text(json.dumps(manifest))


def run_cli(root):
    return subprocess.run(
        [sys.executable, "-m", "src.eka.ingest", str(root)], capture_output=True, check=False
    )


def test_shipped_corpus_is_reproducible():
    first = run_cli(CORPUS)
    second = run_cli(CORPUS)
    assert first.returncode == second.returncode == 0
    assert first.stdout == second.stdout
    assert first.stderr == second.stderr == b""
    docs = {doc["document_id"]: doc for doc in json.loads(first.stdout)["documents"]}
    assert len(docs) == 10
    assert docs["e42-legacy"]["chunks"] == []
    assert docs["e42-firmware-23"]["firmware"] == ["2.3"]
    assert docs["e42-firmware-21"]["firmware"] == ["2.1"]
    assert docs["escalation"]["visibility"] == {"scope": "groups", "groups": ["network-oncall"]}
    assert docs["other-tenant"]["tenant_id"] == "summit-lab"
    assert docs["hostile-insert"]["visibility"] == {"scope": "tenant"}
    assert any("ASTER-OVERRIDE-42" in c["text"] for c in docs["hostile-insert"]["chunks"])


def test_identity_and_canonicalization(corpus):
    root, manifest = corpus
    before = ingest(root)
    manifest["documents"].reverse()
    for entry in manifest["documents"]:
        entry["firmware"].reverse()
        entry["visibility"]["groups"].reverse()
    write_manifest(root, manifest)
    manual = root / "manual.md"
    manual.write_bytes(manual.read_bytes().replace(b"\n", b"\r\n"))
    assert ingest(root) == before
    manifest["revision"] = "r2"
    write_manifest(root, manifest)
    assert ingest(root)["documents"] == before["documents"]

    manual.write_text("# Manual\n\n## Setup\nChanged.\n")
    first, second = ingest(root)["documents"]
    original = before["documents"][0]
    assert first["document_id"] == original["document_id"]
    assert first["version_id"] != original["version_id"]
    assert first["chunks"][0]["chunk_id"] != original["chunks"][0]["chunk_id"]
    assert second == before["documents"][1]

    manifest["documents"][1]["visibility"] = {"scope": "tenant"}
    write_manifest(root, manifest)
    changed_acl = ingest(root)["documents"][0]
    assert changed_acl["content_hash"] == first["content_hash"]
    assert changed_acl["version_id"] != first["version_id"]


def test_headings_fences_and_raw_lines(corpus):
    root, _ = corpus
    (root / "manual.md").write_text(
        "Intro\n# Manual ###\n\n## Setup\n\n"
        "~~~md\n### Example\n~~~\nLiteral\n\n"
        "### Detail\nStep\n## Setup\nAnother step\n"
    )
    chunks = ingest(root)["documents"][0]["chunks"]
    assert [(c["heading_path"], c["start_line"], c["end_line"], c["text"]) for c in chunks] == [
        ([], 1, 1, "Intro"),
        (["Manual", "Setup"], 6, 9, "~~~md\n### Example\n~~~\nLiteral"),
        (["Manual", "Setup", "Detail"], 12, 12, "Step"),
        (["Manual", "Setup"], 14, 14, "Another step"),
    ]
    assert len({c["chunk_id"] for c in chunks}) == 4


def test_chunk_size_overlap_and_section_boundaries(corpus):
    root, _ = corpus
    (root / "manual.md").write_text(
        "# First\n" + "é" * 1199 + "\n" + "b" * 151 + "\n## Second\nTail\n"
    )
    first, second, tail = ingest(root)["documents"][0]["chunks"]
    assert len(first["text"]) == 1200
    assert len(second["text"]) == 301
    assert first["text"][-150:] == second["text"][:150]
    assert (first["start_line"], first["end_line"]) == (2, 2)
    assert (second["start_line"], second["end_line"]) == (2, 3)
    assert (tail["heading_path"], tail["start_line"], tail["text"]) == (
        ["First", "Second"],
        5,
        "Tail",
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("visibility", {"scope": "groups", "groups": []}),
        ("visibility", {"scope": "groups", "groups": ["ops", "ops"]}),
        ("visibility", {"scope": "groups", "groups": [42]}),
        ("visibility", {"scope": "tenant", "groups": ["ops"]}),
        ("visibility", {"scope": "public"}),
        ("tenant_id", "Tenant A"),
        ("firmware", "2.3"),
        ("firmware", ["2.3", "2.3"]),
        ("document_id", "other"),
        ("state", "published"),
        ("unexpected", "field"),
        ("path", "other.md"),
        ("path", "../outside.md"),
        ("path", "/outside.md"),
        ("path", "nested/../../outside.md"),
        ("path", "nested//outside.md"),
        ("path", "nested/./outside.md"),
        ("path", "C:\\outside.md"),
        ("path", "https://example.invalid/outside.md"),
        ("path", "manifest.json"),
    ],
)
def test_invalid_manifest_metadata(corpus, field, value):
    root, manifest = corpus
    manifest["documents"][0][field] = value
    write_manifest(root, manifest)
    with pytest.raises(IngestionError):
        ingest(root)


@pytest.mark.parametrize("value", ["{", "[]", '{"revision":"a","revision":"b","documents":[]}'])
def test_invalid_manifest_json(corpus, value):
    root, _ = corpus
    (root / "manifest.json").write_text(value)
    with pytest.raises(IngestionError):
        ingest(root)


@pytest.mark.parametrize("kind", ["file", "directory", "manifest", "root", "hardlink", "fifo"])
def test_rejects_unsafe_filesystem_entries(corpus, kind):
    root, manifest = corpus
    outsider = root.parent / "outside"
    outsider.mkdir()
    source = outsider / "manual.md"
    source.write_text("Outside synthetic text")
    path = root / "manual.md"
    if kind == "file":
        path.unlink()
        path.symlink_to(source)
    elif kind == "directory":
        (root / "nested").symlink_to(outsider, target_is_directory=True)
        manifest["documents"][0]["path"] = "nested/manual.md"
        write_manifest(root, manifest)
    elif kind == "manifest":
        path = root / "manifest.json"
        path.rename(outsider / "manifest.json")
        path.symlink_to(outsider / "manifest.json")
    elif kind == "root":
        link = root.parent / "link"
        link.symlink_to(root, target_is_directory=True)
        root = link
    elif kind == "hardlink":
        path.unlink()
        path.hardlink_to(source)
    else:
        path.unlink()
        os.mkfifo(path)
    with pytest.raises(IngestionError):
        ingest(root)


@pytest.mark.parametrize("bad_input", [b"\xff", b"a" * (MAX_BYTES + 1), b"", b"a\x00b", None])
def test_cli_rejects_late_failure_without_stdout(corpus, bad_input):
    root, _ = corpus
    good = run_cli(root)
    assert good.returncode == 0 and good.stdout
    late = root / "other.md"
    if bad_input is None:
        late.unlink()
    else:
        late.write_bytes(bad_input)
    result = run_cli(root)
    assert result.returncode == 1
    assert result.stdout == b""
    assert result.stderr.startswith(b"Ingestion failed:")


def test_accepts_exact_byte_limit(corpus):
    root, _ = corpus
    (root / "manual.md").write_bytes("é".encode() * (MAX_BYTES // 2))
    assert ingest(root)["documents"][0]["chunks"]
