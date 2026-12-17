"""SQLite vector publication, exact cosine retrieval and experimental ranking."""

import json
import math
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from enum import StrEnum
from heapq import nsmallest
from itertools import batched, chain, islice
from time import perf_counter_ns
from unicodedata import normalize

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
from .embeddings import normalize as normalize_vector
from .ingest import canonical_json, digest

MAX_TOP_K = 50
_FUSION_DEPTH = 20
_SHALLOW_FUSION_DEPTH = 8
_RRF_CONSTANT = 60
_MAX_MATCH_TERMS = 32
_KEYWORD = re.compile(r"[^\W_]+(?:[-_.][^\W_]+)*")


class RetrievalStrategy(StrEnum):
    DENSE = "dense"
    SPARSE = "sparse"
    RRF = "rrf"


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


class EvidenceUnavailable(IndexUnavailable):
    """A requested reference fails current authorization or firmware applicability."""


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


def _dense_rank(rows, query, depth):
    def score(row):
        vector = json.loads(row["vector"])
        return (math.fsum(a * b for a, b in zip(query, vector, strict=True)), row["chunk_id"])

    return nsmallest(depth, map(score, rows), key=lambda item: (-item[0], item[1]))


def _keywords(text):
    return _KEYWORD.findall(normalize("NFKC", text).casefold())


@contextmanager
def _sparse_index(chunks):
    # Build from eligible rows only. FTS5's document frequencies and length
    # statistics must obey the same authorization and firmware as the hits.
    with closing(sqlite3.connect(":memory:")) as index:
        try:
            index.execute(
                """CREATE VIRTUAL TABLE keywords USING fts5(
                    chunk_id UNINDEXED, document_id UNINDEXED, body,
                    tokenize = "unicode61 tokenchars '-_.'"
                )"""
            )
        except sqlite3.OperationalError as exc:
            if str(exc) != "no such module: fts5":
                raise
            raise IndexUnavailable("Experimental sparse retrieval requires SQLite FTS5") from None
        index.executemany(
            "INSERT INTO keywords VALUES (?, ?, ?)",
            (
                (chunk_id, document_id, " ".join(_keywords(text)))
                for chunk_id, document_id, text in chunks
            ),
        )
        yield index


def _sparse_matches(index, match, depth, documents=None):
    scope = ""
    params = [match]
    if documents is not None:
        if not documents:
            return []
        scope = " AND document_id IN (" + ",".join("?" for _ in documents) + ")"
        params.extend(sorted(documents))
    return index.execute(
        "SELECT -bm25(keywords) AS score, chunk_id FROM keywords WHERE keywords MATCH ?"
        + scope
        + " ORDER BY score DESC, chunk_id LIMIT ?",
        (*params, depth),
    ).fetchall()


def _sparse_rank(rows, question, depth, *, include_headings=False):
    return _sparse_rankings(rows, (question,), depth, include_headings=include_headings)[0]


def _sparse_rankings(rows, questions, depth, *, include_headings, focused_documents=()):
    matches = [
        " OR ".join(f'"{term}"' for term in islice(dict.fromkeys(_keywords(q)), _MAX_MATCH_TERMS))
        for q in questions
    ]
    if not any(matches):
        return [[] for _ in matches]

    def search_text(row):
        chunk = json.loads(row["payload"])
        if not include_headings:
            return chunk["text"]
        title = json.loads(row["metadata"])["title"]
        return " ".join([title, *chunk["heading_path"], chunk["text"]])

    chunks = ((row["chunk_id"], row["document_id"], search_text(row)) for row in rows)
    with _sparse_index(chunks) as index:
        scopes = (None, *focused_documents) if focused_documents else (None,) * len(matches)
        return [
            _sparse_matches(index, match, depth, documents) if match else []
            for match, documents in zip(matches, scopes, strict=True)
        ]


def _fuse(dense, sparse, top_k):
    scores = {}
    for ranking in (dense, sparse):
        for rank, (_, chunk_id) in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (_RRF_CONSTANT + rank)
    return nsmallest(
        top_k,
        ((score, chunk_id) for chunk_id, score in scores.items()),
        key=lambda item: (-item[0], item[1]),
    )


def _ranked_evidence(rows, ranking):
    by_id = {row["chunk_id"]: row for row in rows}
    return [dict(_evidence_payload(by_id[chunk_id]), score=score) for score, chunk_id in ranking]


def _related_sections(anchor, nearby):
    depth = min(len(anchor), len(nearby))
    return anchor[:depth] == nearby[:depth] or anchor[:-1] == nearby[:-1]


def _reuse_key(row):
    return (row["tenant_id"], row["document_id"], row["visibility"], row["text"])


class VectorStore(CorpusStore):
    """Operator index builds and trusted server-side searches on a corpus file."""

    def __init__(self, path, *, read_only=False, snapshot=None):
        super().__init__(path, read_only=read_only, snapshot=snapshot)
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
            """SELECT c.chunk_id, d.tenant_id, d.document_id,
                      json_extract(c.payload, '$.text') AS text,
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

    def _reusable_vectors(self, profile, key):
        with self._transaction("BEGIN"):
            self._current_build(key)
            reusable = {}
            for row in self._index_rows(key):
                if row["vector"] is None:
                    raise IndexUnavailable("Previous index has a missing vector")
                try:
                    normalize_vector(json.loads(row["vector"]), profile.dimension)
                except ValueError, TypeError, EmbeddingError:
                    raise IndexUnavailable("Previous index has an invalid vector") from None
                reusable[_reuse_key(row)] = row["vector"]
            return reusable

    def matching_vectors(self, provider, inputs):
        """Read compatible vectors for exact reviewed chunk, visibility and text inputs."""
        profile, key = _profile(provider)
        with self._transaction("BEGIN"):
            self._current_build(key)
            matches = {}
            for row in self._index_rows(key):
                item = DocumentEmbeddingInput(row["chunk_id"], row["visibility"], row["text"])
                if item in inputs:
                    matches[item] = normalize_vector(json.loads(row["vector"]), profile.dimension)
            return matches

    def build_index(
        self, provider: EmbeddingProvider, *, expected_generation: int, reuse_from=None
    ) -> int:
        """Prepare vectors outside the writer lock and publish a complete index."""
        profile, key = _profile(provider)
        reusable = {} if reuse_from is None else reuse_from._reusable_vectors(profile, key)
        with self._write():
            self._expect(expected_generation)
            attempt = self._db.execute(
                "UPDATE vector_index SET attempt = attempt + 1 RETURNING attempt"
            ).fetchone()[0]

        with self._transaction("BEGIN"):
            self._expect(expected_generation)
            rows = self._index_rows(key)

        prepared = []
        missing = []
        for row in rows:
            vector = row["vector"] or reusable.get(_reuse_key(row))
            if vector is None:
                missing.append(row)
            else:
                prepared.append((row["chunk_id"], vector))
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

    def _candidate_rows(self, build, params, firmware):
        with self._transaction("BEGIN"):
            if self._current_build(build.profile_key) != build:
                raise IndexUnavailable("Index changed during query embedding")
            return self._db.execute(_CANDIDATES, {**params, "firmware": firmware}).fetchall()

    def comparison_snapshot(self, principal_id, question, provider, *, firmware=None):
        """Rank up to 50 candidates per strategy with one query embedding and SQL snapshot."""
        params = _principal_params(principal_id)
        if params is None:
            return None, {}, {}
        question = query_inputs(question, firmware)
        profile, key = _profile(provider)
        build = self._current_build(key)
        start = perf_counter_ns()
        (query,) = embed_normalized(provider, profile, (question,), query=True)
        embedded = perf_counter_ns()
        rows = self._candidate_rows(build, params, firmware)
        selected = perf_counter_ns()
        dense = _dense_rank(rows, query, MAX_TOP_K)
        dense_done = perf_counter_ns()
        sparse = _sparse_rank(rows, question, MAX_TOP_K)
        sparse_done = perf_counter_ns()
        rankings = {
            "dense": dense,
            "sparse": sparse,
            "rrf_shallow": _fuse(
                dense[:_SHALLOW_FUSION_DEPTH], sparse[:_SHALLOW_FUSION_DEPTH], _SHALLOW_FUSION_DEPTH
            ),
            "rrf": _fuse(dense[:_FUSION_DEPTH], sparse[:_FUSION_DEPTH], _FUSION_DEPTH),
            "rrf_deep": _fuse(dense, sparse, MAX_TOP_K),
        }
        results = {name: _ranked_evidence(rows, ranked) for name, ranked in rankings.items()}
        if self._current_build(key) != build:
            raise IndexUnavailable("Index changed during ranking")
        return (
            build,
            results,
            {
                "query_embedding": embedded - start,
                "eligible_rows": selected - embedded,
                "dense_50": dense_done - selected,
                "sparse_50": sparse_done - dense_done,
                "fusion_and_evidence": perf_counter_ns() - sparse_done,
            },
        )

    def search(
        self,
        principal_id: str,
        question: str,
        provider: EmbeddingProvider,
        *,
        firmware: str | None = None,
        top_k: int = 5,
        strategy: RetrievalStrategy = RetrievalStrategy.DENSE,
    ):
        """Rank authorized, applicable chunks, embedding the question for dense and RRF."""
        _, hits = self.search_snapshot(
            principal_id, question, provider, firmware=firmware, top_k=top_k, strategy=strategy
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
        strategy: RetrievalStrategy = RetrievalStrategy.DENSE,
        search_terms: str | None = None,
        focused_terms: tuple[str, ...] = (),
        focused_documents: tuple[frozenset[str] | None, ...] = (),
        eligible=None,
        on_candidates=None,
        include_neighbors=False,
        include_hybrid_candidates=False,
    ):
        """Return the ranked hits and the exact build that produced them."""
        params = _principal_params(principal_id)
        if params is None:
            return None, []
        if type(top_k) is not int or not 1 <= top_k <= MAX_TOP_K:
            raise ValueError("Invalid retrieval top_k")
        question = query_inputs(question, firmware)
        strategy = RetrievalStrategy(strategy)
        if include_hybrid_candidates and strategy != RetrievalStrategy.RRF:
            raise ValueError("Hybrid candidates require reciprocal rank fusion")
        if focused_terms and (strategy == RetrievalStrategy.DENSE or len(focused_terms) > 4):
            raise ValueError("Focused retrieval requires bounded sparse searches")
        if focused_documents and len(focused_documents) != len(focused_terms):
            raise ValueError("Focused document scopes must match their searches")

        profile, key = _profile(provider)
        build = self._current_build(key)
        rows = self._candidate_rows(build, params, firmware)
        if eligible is not None:
            rows = [row for row in rows if eligible(_evidence_payload(row))]
        if on_candidates is not None:
            on_candidates(len(rows))
        if eligible is not None and not rows:
            if self._current_build(key) != build:
                raise IndexUnavailable("Index changed before ranking")
            return build, []
        if strategy != RetrievalStrategy.SPARSE:
            (query,) = embed_normalized(provider, profile, (question,), query=True)

        focused = []
        if strategy != RetrievalStrategy.DENSE:
            depth = top_k if strategy == RetrievalStrategy.SPARSE else max(_FUSION_DEPTH, top_k)
            if focused_terms:
                sparse, *focused = _sparse_rankings(
                    rows,
                    (search_terms or question, *focused_terms),
                    depth,
                    include_headings=search_terms is not None,
                    focused_documents=focused_documents,
                )
            elif search_terms is None:
                sparse = _sparse_rank(rows, question, depth)
            else:
                sparse = _sparse_rank(rows, search_terms or question, depth, include_headings=True)
        if strategy == RetrievalStrategy.DENSE:
            ranked = _dense_rank(rows, query, top_k)
        elif strategy == RetrievalStrategy.SPARSE:
            ranked = sparse
        else:
            dense = _dense_rank(rows, query, depth)
            ranked = _fuse(dense, sparse, top_k)
            if include_hybrid_candidates:
                # Keep leading single-channel hits that fusion can displace.
                width = min(8, top_k)
                candidates = dict.fromkeys(chunk_id for _, chunk_id in ranked)
                for _, chunk_id in chain(dense[:width], sparse[:width]):
                    if chunk_id not in candidates:
                        ranked.append((0.0, chunk_id))
                        candidates[chunk_id] = None
        if focused:
            candidates = {chunk_id for _, chunk_id in ranked}
            for channel in focused:
                for _, chunk_id in channel[: min(5, top_k)]:
                    if chunk_id not in candidates:
                        ranked.append((0.0, chunk_id))
                        candidates.add(chunk_id)
        hits = _ranked_evidence(rows, ranked)
        if include_hybrid_candidates:
            dense_ranks = {chunk: index for index, (_, chunk) in enumerate(dense, 1)}
            sparse_ranks = {chunk: index for index, (_, chunk) in enumerate(sparse, 1)}
            for hit, (_, chunk) in zip(hits, ranked, strict=True):
                hit["dense_rank"] = dense_ranks.get(chunk)
                hit["sparse_rank"] = sparse_ranks.get(chunk)
        if focused:
            focus_ranks = [
                {chunk: rank for rank, (_, chunk) in enumerate(channel, 1)} for channel in focused
            ]
            for hit, (_, chunk) in zip(hits, ranked, strict=True):
                hit["focus_ranks"] = tuple(channel.get(chunk) for channel in focus_ranks)
        if include_neighbors:
            by_position = {
                (row["document_id"], row["version_id"], json.loads(row["payload"])["ordinal"]): row
                for row in rows
            }
            positions = {row["evidence_id"]: position for position, row in by_position.items()}
            for hit in hits:
                document, version, ordinal = positions[hit["evidence_id"]]
                neighbors = (
                    by_position.get((document, version, ordinal + offset))
                    for offset in (-1, 1, -2, 2)
                )
                hit["neighbors"] = [
                    candidate
                    for row in neighbors
                    if row is not None
                    and _related_sections(
                        hit["section"], (candidate := _evidence_payload(row))["section"]
                    )
                ]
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
                    raise EvidenceUnavailable("Query evidence is unavailable")
                evidence.append(item)
            return evidence

    def indexed_evidence(self, principal_id: str, evidence_id: str):
        """Resolve evidence in the current build under the current effective policy."""
        params = _principal_params(principal_id)
        if params is None or not isinstance(evidence_id, str) or len(evidence_id) != 64:
            return None
        row = self._db.execute(_EVIDENCE, {**params, "evidence": evidence_id}).fetchone()
        return _evidence_payload(row) if row is not None else None
