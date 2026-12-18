"""Complete the notices on a byte-identical local copy of a finished Vertex release."""

import argparse
import json
import os
import shutil
import sqlite3
from contextlib import closing
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import mkdtemp

from src.eka.framework_pipeline import frame_json, strict_json
from src.eka.framework_vertex_index import verified_provenance
from src.eka.knowledge_profiles import SOURCE_NOTICES

MANIFEST = "vertex-provenance.json"
NOTICE = "data-notices.txt"
COUNTS = {"employee-knowledge": 3677, "wix-support": 470}


def hash_file(path):
    if not path.is_file() or path.resolve(strict=True) != path:
        raise ValueError(f"Expected a canonical regular file: {path}")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def checked_indexes(root, hashes):
    if type(hashes) is not dict or hashes.keys() != COUNTS.keys():
        raise ValueError("Expected exactly the two customer profile fingerprints")
    for profile in COUNTS:
        index = root / profile / "index.db"
        if any(os.path.lexists(f"{index}{suffix}") for suffix in ("-wal", "-shm", "-journal")):
            raise ValueError(f"Unexpected SQLite sidecar: {index}")
        if hash_file(index) != hashes[profile]:
            raise ValueError(f"Index fingerprint mismatch: {index}")
        with closing(sqlite3.connect(index.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            if db.execute("SELECT count(*) FROM vectors").fetchone() != (COUNTS[profile],):
                raise ValueError(f"Vector count mismatch: {index}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument(
        "worker_manifest_sha256", help="Exact final digest from the migration worker"
    )
    args = parser.parse_args()

    source = args.source
    original = source / MANIFEST
    if hash_file(original) != args.worker_manifest_sha256:
        raise ValueError("Completed manifest differs from the migration worker's final digest")
    raw = original.read_bytes()
    if sha256(raw).hexdigest() != args.worker_manifest_sha256:
        raise ValueError("Completed manifest changed during read")
    manifest = strict_json(raw)
    if manifest["counts"] != COUNTS:
        raise ValueError("Expected all 4,147 completed vectors")
    hashes = manifest["index_sha256"]
    version = manifest["model_version_id"]
    checked_indexes(source, hashes)

    expected_notice = SOURCE_NOTICES.encode("utf-8")
    notice_hash = sha256(expected_notice).hexdigest()
    if "data_notices_sha256" in manifest:
        if hash_file(source / NOTICE) != notice_hash:
            raise ValueError("The published notices differ from the pinned source text")
        verified_provenance(source, args.worker_manifest_sha256, version)
        release, digest = source, args.worker_manifest_sha256
    else:
        if os.path.lexists(source / NOTICE):
            raise ValueError("Unexpected unbound notices in the original release")
        os.umask(0o077)
        stage = Path(mkdtemp(prefix=".eka-vertex-licensed-", dir=source.parent))
        try:
            release = stage / "release"
            release.mkdir(mode=0o700)
            for profile in COUNTS:
                (release / profile).mkdir(mode=0o700)
                shutil.copyfile(source / profile / "index.db", release / profile / "index.db")
            checked_indexes(release, hashes)
            (release / "vertex-provenance.original.json").write_bytes(raw)
            (release / NOTICE).write_bytes(expected_notice)
            manifest["data_notices_sha256"] = notice_hash
            (release / MANIFEST).write_text(frame_json(manifest) + "\n", encoding="utf-8")
            digest = hash_file(release / MANIFEST)
            verified_provenance(release, digest, version)
        except BaseException:
            shutil.rmtree(stage)
            raise

    print(
        json.dumps(
            {
                "activation_indexes": str(release),
                "original_provenance_sha256": args.worker_manifest_sha256,
                "activation_provenance_sha256": digest,
                "data_notices_sha256": notice_hash,
                "index_sha256": hashes,
                "model_version_id": version,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
