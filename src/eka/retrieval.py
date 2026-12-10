"""Offline index publication and exact cosine retrieval for the SQLite corpus."""

import json
import math
from dataclasses import asdict, dataclass
from itertools import batched

from .corpus import (
    _AUTHORIZED,
    CorpusStore,
    PublicationConflict,
    _evidence_payload,
    _principal_params,
)
from .embeddings import (
    MAX_BATCH,
    DocumentEmbeddingInput,
    EmbeddingError,
    EmbeddingProfile,
    EmbeddingProvider,
    embed_normalized,
)
from .ingest import canonical_json, digest

MAX_TOP_K = 50

_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS vector_index (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    generation INTEGER NOT NULL,
    attempt INTEGER NOT NULL,
    corpus_generation INTEGER,
    profile TEXT
);
INSERT OR IGNORE INTO vector_index VALUES (1, 0, 0, NULL, NULL);
CREATE TABLE IF NOT EXISTS vectors (
    chunk_id TEXT PRIMARY KEY REFERENCES chunks ON DELETE CASCADE,
    vector TEXT NOT NULL
);
COMMIT;
"""

_INDEXED = (
    _AUTHORIZED
    + """
, indexed AS (
    SELECT a.chunk_id, a.document_id, a.version_id, a.metadata, a.payload, v.vector,
           indexed_key(pub.namespace, pub.generation, idx.generation, a.chunk_id) AS evidence_id
    FROM authorized a
    JOIN vectors v USING (chunk_id)
    CROSS JOIN publication pub
    JOIN vector_index idx ON idx.corpus_generation = pub.generation
)
"""
)

_CANDIDATES = (
    _INDEXED
    + """
SELECT * FROM indexed
WHERE json_array_length(metadata, '$.firmware') = 0
   OR EXISTS (SELECT 1 FROM json_each(metadata, '$.firmware') WHERE value = :firmware)
"""
)

_EVIDENCE = _INDEXED + "SELECT * FROM indexed WHERE evidence_id = :evidence"


class IndexUnavailable(RuntimeError):
    """The published index is absent, stale, or incompatible."""


@dataclass(frozen=True)
class BuildSnapshot:
    namespace: str
    corpus_generation: int
    index_generation: int
    profile_key: str


def indexed_evidence_id(namespace, corpus_generation, index_generation, chunk_id):
    return digest(["vector-evidence", namespace, corpus_generation, index_generation, chunk_id])


def query_inputs(question: str, firmware: str | None) -> str:
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 2000:
        raise ValueError("Invalid retrieval question")
    if firmware is not None and (not isinstance(firmware, str) or not 1 <= len(firmware) <= 64):
        raise ValueError("Invalid firmware")
    return question.strip()


def _profile(provider):
    try:
        profile = provider.profile
    except Exception:
        raise EmbeddingError("Embedding provider failed") from None
    if not isinstance(profile, EmbeddingProfile):
        raise EmbeddingError("Invalid embedding profile")
    return profile, canonical_json(asdict(profile))


class VectorStore(CorpusStore):
    """Operator index builds and trusted server-side searches on a corpus file."""

    def __init__(self, path, *, read_only=False):
        super().__init__(path, read_only=read_only)
        try:
            self._db.create_function(
                "indexed_key",
                4,
                indexed_evidence_id,
                deterministic=True,
            )
            if not read_only:
                self._db.executescript(_SCHEMA)
        except BaseException:
            self._db.close()
            raise

    def _index_rows(self, key):
        return self._db.execute(
            """SELECT c.chunk_id, json_extract(c.payload, '$.text') AS text,
                      p.visibility, vectors.vector
               FROM documents d
               JOIN chunks c ON c.version_id = d.version_id
               JOIN policies p ON p.tenant_id = d.tenant_id AND p.document_id = d.document_id
                              AND p.revision = d.policy_revision
               CROSS JOIN vector_index idx
               LEFT JOIN vectors ON vectors.chunk_id = c.chunk_id AND idx.profile = ?
               WHERE d.state = 'active' AND json_extract(p.visibility, '$.scope') != 'deny'
               ORDER BY c.chunk_id""",
            (key,),
        ).fetchall()

    def index_document_inputs(self):
        """Return exact eligible input provenance for an operator-approved corpus."""
        return frozenset(
            DocumentEmbeddingInput(row["chunk_id"], row["visibility"], row["text"])
            for row in self._index_rows(None)
        )

    def build_index(self, provider: EmbeddingProvider, *, expected_generation: int) -> int:
        """Prepare vectors outside the writer lock and publish a complete index."""
        profile, key = _profile(provider)
        with self._write():
            self._expect(expected_generation)
            attempt = self._db.execute(
                "UPDATE vector_index SET attempt = attempt + 1 RETURNING attempt"
            ).fetchone()[0]

        with self._transaction("BEGIN"):
            self._expect(expected_generation)
            rows = self._index_rows(key)

        prepared = [(row["chunk_id"], row["vector"]) for row in rows if row["vector"] is not None]
        missing = (row for row in rows if row["vector"] is None)
        batch_size = getattr(provider, "document_batch_size", MAX_BATCH)
        if type(batch_size) is not int or not 1 <= batch_size <= MAX_BATCH:
            raise EmbeddingError("Invalid document batching")
        for batch in batched(missing, batch_size):
            documents = tuple(
                DocumentEmbeddingInput(row["chunk_id"], row["visibility"], row["text"])
                for row in batch
            )
            # Catch changes during earlier batches before offering another snapshot to a provider.
            self._expect(expected_generation)
            vectors = embed_normalized(
                provider, profile, tuple(item.text for item in documents), documents=documents
            )
            prepared.extend(
                (row["chunk_id"], canonical_json(vector))
                for row, vector in zip(batch, vectors, strict=True)
            )

        if _profile(provider)[0] != profile:
            raise EmbeddingError("Embedding profile changed")
        with self._write():
            self._expect(expected_generation)
            build = self._db.execute(
                """UPDATE vector_index
                   SET generation = generation + 1, corpus_generation = ?, profile = ?
                   WHERE attempt = ? RETURNING generation""",
                (expected_generation, key, attempt),
            ).fetchone()
            if build is None:
                raise PublicationConflict("Index attempt was overtaken")
            self._db.execute("DELETE FROM vectors")
            self._db.executemany("INSERT INTO vectors VALUES (?, ?)", prepared)
            return build[0]

    def next_indexed_evidence_id(self, chunk_id: str, *, expected_generation: int) -> str:
        """Preview the next index's evidence ID for a private, single-writer run."""
        row = self._db.execute(
            """SELECT indexed_key(pub.namespace, pub.generation, idx.generation + 1, ?)
               FROM publication pub CROSS JOIN vector_index idx
               WHERE pub.generation = ?""",
            (chunk_id, expected_generation),
        ).fetchone()
        if row is None:
            raise PublicationConflict("Corpus generation changed")
        return row[0]

    def _current_build(self, profile_key):
        row = self._db.execute(
            """SELECT pub.namespace, pub.generation, idx.generation FROM vector_index idx
               JOIN publication pub ON pub.generation = idx.corpus_generation
               WHERE idx.profile = ?""",
            (profile_key,),
        ).fetchone()
        if row is None:
            raise IndexUnavailable("No current index for this embedding profile")
        return BuildSnapshot(*row, profile_key)

    def current_build(self, provider: EmbeddingProvider) -> BuildSnapshot:
        """Require an active build for the configured profile and corpus generation."""
        return self._current_build(_profile(provider)[1])

    def search(
        self,
        principal_id: str,
        question: str,
        provider: EmbeddingProvider,
        *,
        firmware: str | None = None,
        top_k: int = 5,
    ):
        """Rank only authorized, applicable chunks. The provider receives the question."""
        _, hits = self.search_snapshot(
            principal_id, question, provider, firmware=firmware, top_k=top_k
        )
        return hits

    def search_snapshot(
        self,
        principal_id: str,
        question: str,
        provider: EmbeddingProvider,
        *,
        firmware: str | None = None,
        top_k: int = 5,
    ):
        """Return the ranked hits and the exact build that produced them."""
        params = _principal_params(principal_id)
        if params is None:
            return None, []
        if type(top_k) is not int or not 1 <= top_k <= MAX_TOP_K:
            raise ValueError("Invalid retrieval top_k")
        question = query_inputs(question, firmware)

        profile, key = _profile(provider)
        build = self._current_build(key)
        (query,) = embed_normalized(provider, profile, (question,), query=True)

        with self._transaction("BEGIN"):
            if self._current_build(key) != build:
                raise IndexUnavailable("Index changed during query embedding")
            rows = self._db.execute(_CANDIDATES, {**params, "firmware": firmware}).fetchall()

        scored = []
        for row in rows:
            vector = json.loads(row["vector"])
            score = math.fsum(a * b for a, b in zip(query, vector, strict=True))
            scored.append((score, row["chunk_id"], row))
        scored.sort(key=lambda item: (-item[0], item[1]))
        hits = [dict(_evidence_payload(row), score=score) for score, _, row in scored[:top_k]]
        if self._current_build(key) != build:
            raise IndexUnavailable("Index changed during ranking")
        return build, hits

    def revalidate(
        self,
        principal_id: str,
        build: BuildSnapshot,
        evidence_ids: tuple[str, ...],
        *,
        firmware: str | None = None,
        check_firmware: bool = True,
    ):
        """Read the batch under the same current build and authorization snapshot."""
        with self._transaction("BEGIN"):
            if self._current_build(build.profile_key) != build:
                raise IndexUnavailable("Index changed during query")
            evidence = []
            for evidence_id in evidence_ids:
                item = self.indexed_evidence(principal_id, evidence_id)
                if item is None or (
                    check_firmware and item["firmware"] and firmware not in item["firmware"]
                ):
                    raise IndexUnavailable("Query evidence is unavailable")
                evidence.append(item)
            return evidence

    def indexed_evidence(self, principal_id: str, evidence_id: str):
        """Resolve evidence in the current build under the current effective policy."""
        params = _principal_params(principal_id)
        if params is None or not isinstance(evidence_id, str) or len(evidence_id) != 64:
            return None
        row = self._db.execute(_EVIDENCE, {**params, "evidence": evidence_id}).fetchone()
        return _evidence_payload(row) if row is not None else None
