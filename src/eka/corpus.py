"""Local operator publication and authorized reads for the synthetic corpus."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .ingest import FORMAT_VERSION, canonical_json, digest, open_manifest, prepare_document

_DENY = {"scope": "deny"}
_PRINCIPALS = {
    "aster-operator": ("harbor-lab", ()),
    "aster-escalation": ("harbor-lab", ("network-oncall",)),
    "partner-operator": ("summit-lab", ()),
}

_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS publication (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    namespace TEXT NOT NULL,
    generation INTEGER NOT NULL,
    attempt INTEGER NOT NULL,
    manifest_revision TEXT
);
INSERT OR IGNORE INTO publication VALUES (1, lower(hex(randomblob(32))), 0, 0, NULL);
CREATE TABLE IF NOT EXISTS documents (
    tenant_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('active', 'superseded', 'deleted')),
    version_id TEXT,
    policy_revision INTEGER NOT NULL CHECK (policy_revision > 0),
    manifest_revision TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (tenant_id, document_id),
    FOREIGN KEY (tenant_id, document_id, version_id)
        REFERENCES versions (tenant_id, document_id, version_id),
    FOREIGN KEY (tenant_id, document_id, policy_revision) REFERENCES policies
        DEFERRABLE INITIALLY DEFERRED,
    CHECK ((state = 'deleted') = (version_id IS NULL))
);
CREATE TABLE IF NOT EXISTS versions (
    version_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    format_version TEXT NOT NULL,
    metadata TEXT NOT NULL,
    ingested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (tenant_id, document_id, version_id),
    FOREIGN KEY (tenant_id, document_id) REFERENCES documents DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE IF NOT EXISTS policies (
    tenant_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    visibility TEXT NOT NULL,
    PRIMARY KEY (tenant_id, document_id, revision),
    FOREIGN KEY (tenant_id, document_id) REFERENCES documents DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY,
    version_id TEXT NOT NULL REFERENCES versions ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE (version_id, ordinal)
);
COMMIT;
"""

_AUTHORIZED = """
WITH authorized AS (
    SELECT evidence_key(pub.namespace, pub.generation, c.chunk_id) AS evidence_id,
           c.chunk_id, d.document_id, d.version_id, v.metadata, c.payload
    FROM documents d
    JOIN policies p USING (tenant_id, document_id)
    JOIN versions v ON v.version_id = d.version_id
    JOIN chunks c ON c.version_id = v.version_id
    CROSS JOIN publication pub
    WHERE d.tenant_id = :tenant AND d.state = 'active' AND p.revision = d.policy_revision
      AND (
          json_extract(p.visibility, '$.scope') = 'tenant'
          OR (
              json_extract(p.visibility, '$.scope') = 'groups'
              AND EXISTS (
                  SELECT 1 FROM json_each(p.visibility, '$.groups') AS allowed
                  JOIN json_each(:groups) AS member ON member.value = allowed.value
              )
          )
      )
)
"""

_READ = (
    _AUTHORIZED
    + """
SELECT * FROM authorized
WHERE :evidence IS NULL OR evidence_id = :evidence
ORDER BY document_id, json_extract(payload, '$.ordinal')
"""
)


def _principal_params(principal_id):
    # The account must come from trusted server code.
    principal = _PRINCIPALS.get(principal_id) if isinstance(principal_id, str) else None
    if principal is None:
        return None
    tenant, groups = principal
    return {"tenant": tenant, "groups": canonical_json(groups)}


def _evidence_payload(row):
    chunk = json.loads(row["payload"])
    metadata = json.loads(row["metadata"])
    return {
        "evidence_id": row["evidence_id"],
        "document_id": row["document_id"],
        "version_id": row["version_id"],
        "title": metadata["title"],
        "firmware": metadata["firmware"],
        "section": chunk["heading_path"],
        "start_line": chunk["start_line"],
        "end_line": chunk["end_line"],
        "excerpt": chunk["text"],
    }


class PublicationConflict(RuntimeError):
    """The expected generation or publication attempt is stale."""


class TombstonedDocument(ValueError):
    """A deleted identity cannot be published again."""


def _intersection(current, target):
    if current == _DENY or target == _DENY:
        return _DENY
    if current["scope"] == "tenant":
        return target
    if target["scope"] == "tenant":
        return current
    groups = sorted(set(current["groups"]).intersection(target["groups"]))
    return {"scope": "groups", "groups": groups} if groups else _DENY


def _target(entry):
    return entry["visibility"] if entry["state"] == "active" else _DENY


def _prepare(root_fd, entry):
    document = prepare_document(root_fd, entry)
    metadata = {key: entry[key] for key in entry.keys() - {"visibility", "state"}}
    version_id = digest([FORMAT_VERSION, metadata, document["content_hash"]])
    identity = (entry["tenant_id"], entry["document_id"])
    for chunk in document["chunks"]:
        chunk["chunk_id"] = digest(
            [*identity, version_id, FORMAT_VERSION, chunk["heading_path"], chunk["ordinal"]]
        )
    return version_id, metadata, document["content_hash"], document["chunks"]


class CorpusStore:
    """Use one instance per connection. Only trusted operator code may write."""

    def __init__(self, path: Path, *, read_only=False, snapshot=None):
        if snapshot is not None and (not read_only or type(snapshot) is not bytes):
            raise ValueError("An in-memory snapshot requires immutable bytes and read-only access")
        target = path.resolve().as_uri() + "?mode=ro" if read_only else path
        self._db = sqlite3.connect(
            ":memory:" if snapshot is not None else target, uri=read_only, autocommit=True
        )
        self._db.row_factory = sqlite3.Row
        self._db.create_function(
            "evidence_key",
            3,
            lambda namespace, gen, chunk: digest([namespace, gen, chunk]),
            deterministic=True,
        )
        try:
            if snapshot is not None:
                self._db.deserialize(snapshot)
                self._db.execute("PRAGMA query_only = ON")
            self._db.execute("PRAGMA foreign_keys = ON")
            if not read_only:
                self._db.executescript(_SCHEMA)
        except BaseException:
            self._db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self._db.close()

    def _write(self):
        return self._transaction("BEGIN IMMEDIATE")

    @contextmanager
    def _transaction(self, begin):
        self._db.execute(begin)
        try:
            yield
            self._db.execute("COMMIT")
        except BaseException:
            if self._db.in_transaction:
                self._db.execute("ROLLBACK")
            raise

    @property
    def generation(self):
        return self._db.execute("SELECT generation FROM publication").fetchone()[0]

    def _expect(self, expected_generation):
        if type(expected_generation) is not int or self.generation != expected_generation:
            raise PublicationConflict("Publication generation changed")

    def _document(self, identity):
        return self._db.execute(
            """SELECT d.state, d.version_id, d.policy_revision, p.visibility
               FROM documents d JOIN policies p USING (tenant_id, document_id)
               WHERE d.tenant_id = ? AND d.document_id = ? AND p.revision = d.policy_revision""",
            identity,
        ).fetchone()

    def _policy(self, identity, current, target):
        if current and json.loads(current["visibility"]) == target:
            return current["policy_revision"]
        revision = current["policy_revision"] + 1 if current else 1
        self._db.execute(
            "INSERT INTO policies VALUES (?, ?, ?, ?)",
            (*identity, revision, canonical_json(target)),
        )
        return revision

    def _reserve(self, manifest, expected_generation):
        with self._write():
            self._expect(expected_generation)
            changed = False
            for entry in manifest:
                identity = (entry["tenant_id"], entry["document_id"])
                current = self._document(identity)
                if current is None or current["state"] == "deleted":
                    continue
                target = _intersection(json.loads(current["visibility"]), _target(entry))
                revision = self._policy(identity, current, target)
                if revision != current["policy_revision"]:
                    self._db.execute(
                        """UPDATE documents SET policy_revision = ?, updated_at = CURRENT_TIMESTAMP
                           WHERE tenant_id = ? AND document_id = ?""",
                        (revision, *identity),
                    )
                    changed = True
            return self._db.execute(
                """UPDATE publication SET generation = generation + ?, attempt = attempt + 1
                   RETURNING attempt""",
                (changed,),
            ).fetchone()[0]

    def publish(self, root: Path, *, expected_generation: int) -> int:
        """Apply revocations, prepare bodies, then atomically publish the batch."""
        with open_manifest(root) as (root_fd, manifest_revision, manifest):
            attempt = self._reserve(manifest, expected_generation)
            prepared = [_prepare(root_fd, entry) for entry in manifest]
        with self._write():
            if self._db.execute("SELECT attempt FROM publication").fetchone()[0] != attempt:
                raise PublicationConflict("Publication attempt was overtaken")
            changed = False
            for entry, document in zip(manifest, prepared, strict=True):
                changed |= self._publish_document(entry, document, manifest_revision)
            return self._db.execute(
                """UPDATE publication SET generation = generation + ?, manifest_revision = ?
                   RETURNING generation""",
                (changed, manifest_revision),
            ).fetchone()[0]

    def _publish_document(self, entry, prepared, manifest_revision):
        identity = (entry["tenant_id"], entry["document_id"])
        current = self._document(identity)
        if current and current["state"] == "deleted":
            raise TombstonedDocument("Deleted corpus identity")
        version, metadata, content_hash, chunks = prepared
        state = entry["state"]
        target = _target(entry)
        if current and (
            current["version_id"],
            current["state"],
            json.loads(current["visibility"]),
        ) == (version, state, target):
            return False
        revision = self._policy(identity, current, target)
        self._db.execute(
            """INSERT INTO versions
                   (version_id, tenant_id, document_id, content_hash, format_version, metadata)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(version_id) DO NOTHING""",
            (version, *identity, content_hash, FORMAT_VERSION, canonical_json(metadata)),
        )
        self._db.executemany(
            """INSERT INTO chunks VALUES (?, ?, ?, ?) ON CONFLICT(chunk_id) DO NOTHING""",
            ((c["chunk_id"], version, c["ordinal"], canonical_json(c)) for c in chunks),
        )
        self._db.execute(
            """INSERT INTO documents
                   (tenant_id, document_id, state, version_id, policy_revision, manifest_revision)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(tenant_id, document_id) DO UPDATE SET
                   state = excluded.state, version_id = excluded.version_id,
                   policy_revision = excluded.policy_revision,
                   manifest_revision = excluded.manifest_revision,
                   updated_at = CURRENT_TIMESTAMP""",
            (*identity, state, version, revision, manifest_revision),
        )
        return True

    def delete(self, tenant_id: str, document_id: str, *, expected_generation: int) -> int:
        """Permanently retire an existing identity and remove its stored bodies."""
        identity = (tenant_id, document_id)
        with self._write():
            self._expect(expected_generation)
            current = self._document(identity)
            if current is None:
                raise KeyError("Unknown corpus identity")
            if current["state"] == "deleted":
                return self.generation
            revision = self._policy(identity, current, _DENY)
            self._db.execute(
                """UPDATE documents SET state = 'deleted', version_id = NULL, policy_revision = ?,
                   updated_at = CURRENT_TIMESTAMP
                   WHERE tenant_id = ? AND document_id = ?""",
                (revision, *identity),
            )
            self._db.execute(
                "DELETE FROM versions WHERE tenant_id = ? AND document_id = ?", identity
            )
            return self._db.execute(
                """UPDATE publication SET generation = generation + 1, attempt = attempt + 1
                   RETURNING generation"""
            ).fetchone()[0]

    def _read(self, principal_id, evidence_id=None):
        params = _principal_params(principal_id)
        if params is None:
            return []
        rows = self._db.execute(_READ, {**params, "evidence": evidence_id})
        return [_evidence_payload(row) for row in rows]

    def candidates(self, principal_id: str):
        """Return active authorized chunks in stable document and ordinal order."""
        return self._read(principal_id)

    def evidence(self, principal_id: str, evidence_id: str):
        """Resolve a current authorized ID or return the same unavailable result."""
        if not isinstance(evidence_id, str) or len(evidence_id) != 64:
            return None
        return next(iter(self._read(principal_id, evidence_id)), None)
