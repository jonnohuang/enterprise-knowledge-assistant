"""LlamaIndex-owned retrieval, evidence processing and single-pass synthesis."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256

from llama_index.core.callbacks import CallbackManager
from llama_index.core.indices.prompt_helper import ChatPromptHelper, PromptHelper
from llama_index.core.llms import CompletionResponse, CustomLLM, LLMMetadata
from llama_index.core.postprocessor.types import BaseNodePostprocessor
from llama_index.core.prompts import PromptTemplate
from llama_index.core.query_engine import RetrieverQueryEngine
from llama_index.core.response_synthesizers import SimpleSummarize
from llama_index.core.retrievers import BaseRetriever, QueryFusionRetriever
from llama_index.core.retrievers.fusion_retriever import FUSION_MODES
from llama_index.core.schema import MetadataMode, NodeWithScore, TextNode
from pydantic import PrivateAttr

from .corpus import _evidence_payload, _principal_params
from .development_quota import REQUEST_BYTES
from .egress import CampaignFailure
from .embeddings import embed_normalized
from .ingest import digest, unique_keys
from .knowledge_applicability import policy_intent, segment_applicable
from .retrieval import EvidenceUnavailable, _dense_rank, _sparse_rank, indexed_evidence_id
from .safety import evidence_is_safe

FRAME = "EKA_RENDER_V1\nQUESTION {query_str}\nEVIDENCE_BEGIN\n{context_str}\nEVIDENCE_END\n"
IDENTITY = "eka_identity_v1"
DEPTH = 8
GROUNDED_DEPTH = 6
MAX_OUTPUT = 800


class ContextOverflow(ValueError):
    """The framework could not preserve the complete authorized frame."""

    def __init__(self, message, *, check=None, size=None, limit=None):
        super().__init__(message)
        self.measurement = {"check": check, "bytes": size, "limit": limit} if check else None


def frame_json(value):
    return json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def strict_json(value):
    def reject_constant(_):
        raise ValueError("Non-finite JSON constant")

    return json.loads(value, object_pairs_hook=unique_keys, parse_constant=reject_constant)


def _decode_frame_line(line):
    payload = strict_json(line)
    if frame_json(payload) != line:
        raise ValueError("Noncanonical frame")
    return payload


@dataclass(frozen=True)
class IndexedSegment:
    identity: str
    line: str
    node_hash: str


class RequestEvidence:
    def __init__(
        self,
        store,
        embedding,
        principal,
        question,
        firmware,
        *,
        eligible=None,
        fits_context=None,
        current_question=None,
        topic_evidence_id=None,
        depth=DEPTH,
        context_bytes=REQUEST_BYTES,
    ):
        self.store = store
        self.embedding = embedding
        self.principal = principal
        self.question = question
        self.firmware = firmware
        self.eligible = eligible
        self.fits_context = fits_context
        self.current_question = current_question
        self.topic_evidence_id = topic_evidence_id
        self.depth = depth
        self.context_bytes = context_bytes
        self.build = store.current_build(embedding)
        params = _principal_params(principal)
        if params is None:
            raise CampaignFailure("forbidden")
        self.records = {}
        self.by_chunk = {}
        self.offered = ()
        self.trace = {}
        self.chunk_ids = {}
        hashes = {}
        rows = []
        for row in store._candidate_rows(self.build, params, firmware):
            evidence = _evidence_payload(row)
            if not evidence_is_safe(evidence) or (eligible is not None and not eligible(evidence)):
                continue
            node = self._node(row["chunk_id"], evidence)
            record = IndexedSegment(node.metadata[IDENTITY], node.text, node.hash)
            if (node.node_id in self.records and self.records[node.node_id] != record) or (
                node.hash in hashes and hashes[node.hash] != node.node_id
            ):
                raise EvidenceUnavailable("Inconsistent indexed evidence identity")
            self.records[node.node_id] = record
            self.by_chunk[row["chunk_id"]] = node.node_id
            self.chunk_ids[node.node_id] = row["chunk_id"]
            hashes[node.hash] = node.node_id
            rows.append(row)
        self.rows = tuple(rows)
        self.trace["authorized_candidates"] = len(rows)
        if self.eligible is not None:
            self.trace["eligible_chunk_ids"] = sorted(self.by_chunk)
            self.trace["arm_ids"] = {"dense": [], "sparse": []}
            self.trace["recalled_ids"] = []
            self.trace["fused_ids"] = []
            self.trace["intended_ids"] = []
            self.trace["rendered_ids"] = []
            self.trace["offered_ids"] = []
            self.trace["chunk_ids"] = {}

    def authorize_embedding(self):
        # Customer mode uses an immutable, preverified snapshot and filters the entire
        # shared candidate set before either arm can run. The build must still match.
        if self.eligible is not None:
            if self.store.current_build(self.embedding) != self.build:
                raise EvidenceUnavailable("Index changed before embedding")
        else:
            self.current_rows(self.records)

    def _node(self, chunk_id, evidence):
        build = self.build
        evidence_id = indexed_evidence_id(
            build.namespace, build.corpus_generation, build.index_generation, chunk_id
        )
        if evidence_id != evidence["evidence_id"]:
            raise EvidenceUnavailable("Indexed identity mismatch")
        text = evidence["excerpt"]
        text.encode("utf-8")
        identity = frame_json(
            [
                build.namespace,
                build.corpus_generation,
                build.index_generation,
                build.profile_key,
                evidence["document_id"],
                evidence["version_id"],
                chunk_id,
                evidence_id,
                evidence["start_line"],
                evidence["end_line"],
                digest(text),
            ]
        )
        return _text_node(evidence_id, identity, frame_json({"id": evidence_id, "text": text}))

    def _ranked_node(self, score, chunk_id):
        evidence_id = self.by_chunk[chunk_id]
        record = self.records[evidence_id]
        node = _text_node(evidence_id, record.identity, record.line)
        if node.hash != record.node_hash:
            raise EvidenceUnavailable("Indexed hash changed before fusion")
        return NodeWithScore(node=node, score=score)

    def _context_neighbor(self):
        chunk_id = self.chunk_ids.get(self.topic_evidence_id)
        if chunk_id is None:
            return None
        seed = next(row for row in self.rows if row["chunk_id"] == chunk_id)
        candidates = {
            row["chunk_id"]: row for row in self.rows if row["document_id"] != seed["document_id"]
        }
        nearby = _dense_rank(candidates.values(), json.loads(seed["vector"]), 2 * self.depth)
        # Keep the prior topic as a retrieval constraint while ranking the
        # neighboring passages for the current turn.
        relevant = _sparse_rank(
            tuple(candidates[chunk] for _, chunk in nearby), self.current_question, 1
        )
        ranking = relevant or nearby
        return self._ranked_node(*ranking[0]) if ranking else None

    def ranked_nodes(self, dense):
        if not self.rows:
            return []
        if dense:
            (vector,) = embed_normalized(
                self.embedding, self.embedding.profile, (self.question,), query=True
            )
            ranking = _dense_rank(self.rows, vector, self.depth)
        else:
            ranking = _sparse_rank(self.rows, self.current_question or self.question, self.depth)
        nodes = [self._ranked_node(score, chunk_id) for score, chunk_id in ranking]
        arm = "dense" if dense else "sparse"
        self.trace[arm] = len(nodes)
        if self.eligible is not None:
            self.trace["arm_ids"][arm] = [node.node.node_id for node in nodes]
            recalled = list(
                dict.fromkeys(self.trace["arm_ids"]["dense"] + self.trace["arm_ids"]["sparse"])
            )
            self.trace["recalled_ids"] = recalled
            self.trace["chunk_ids"] = {key: self.chunk_ids[key] for key in recalled}
        return nodes

    def current_rows(self, ids):
        current = self.store.revalidate(
            self.principal, self.build, tuple(ids), firmware=self.firmware
        )
        for row in current:
            record = self.records.get(row["evidence_id"])
            if (
                record is None
                or not evidence_is_safe(row)
                or (self.eligible is not None and not self.eligible(row))
            ):
                raise EvidenceUnavailable("Indexed identity no longer authorized")
            chunk_id = strict_json(record.identity)[6]
            node = self._node(chunk_id, row)
            if IndexedSegment(node.metadata[IDENTITY], node.text, node.hash) != record:
                raise EvidenceUnavailable("Indexed content changed")
        return current

    def apply_policy(self, nodes):
        ids = tuple(item.node.node_id for item in nodes)
        if len(set(ids)) != len(ids):
            raise EvidenceUnavailable("Duplicate fused identity")
        fused_ids = ids
        if self.eligible is not None and not set(fused_ids) <= set(self.trace["recalled_ids"]):
            raise EvidenceUnavailable("Fused identity was absent from both authorized arms")
        if context := self._context_neighbor():
            context_id = context.node.node_id
            if context_id not in fused_ids:
                nodes = [*nodes[: self.depth - 1], context]
                ids = tuple(item.node.node_id for item in nodes)
            self.trace["context_candidate_id"] = context_id
            self.trace["chunk_ids"][context_id] = self.chunk_ids[context_id]
        rows = self.current_rows(ids)
        intent = None if self.current_question is not None else policy_intent(self.question)
        accepted = []
        for item, row in zip(nodes, rows, strict=True):
            node = item.node
            record = self.records[node.node_id]
            if (
                type(node) is not TextNode
                or node.metadata != {IDENTITY: record.identity}
                or node.text != record.line
                or node.hash != record.node_hash
                or node.relationships
                or node.get_content(MetadataMode.LLM) != record.line
                or node.get_content(MetadataMode.EMBED) != record.line
            ):
                raise EvidenceUnavailable("Fused node does not match indexed identity")
            if self.current_question is not None or segment_applicable(
                intent, self.question, row, row["excerpt"]
            ):
                accepted.append(item)
        self.offered = tuple(item.node.node_id for item in accepted)
        self.trace["fused"] = len(fused_ids)
        if self.eligible is None:
            self.trace["offered"] = len(accepted)
        else:
            self.trace.update(fused_ids=list(fused_ids), intended_ids=list(self.offered))
        if self.fits_context is not None and accepted:
            frame = FRAME.format(
                query_str=frame_json(self.question),
                context_str="\n".join(item.node.text for item in accepted),
            )
            rows = [strict_json(item.node.text) for item in accepted]
            self._check_frame_size(frame)
            if not self.fits_context(self.question, rows):
                raise ContextOverflow("Complete applicable context exceeds the wire budget")
        return accepted

    def _check_frame_size(self, frame):
        size = len(frame.encode("ascii"))
        limit = self.context_bytes - MAX_OUTPUT
        if size > limit:
            raise ContextOverflow(
                "Complete frame exceeds the local context budget",
                check="native_frame",
                size=size,
                limit=limit,
            )

    def decode_render(self, prompt):
        expected = FRAME.format(
            query_str=frame_json(self.question),
            context_str="\n".join(self.records[key].line for key in self.offered),
        )
        self._check_frame_size(expected)
        if not self.offered or type(prompt) is not str or prompt != expected:
            raise ValueError("Rendered frame did not preserve authorized passages")
        lines = prompt.split("\n")
        question = _decode_frame_line(lines[1].removeprefix("QUESTION "))
        rows = [_decode_frame_line(line) for line in lines[3:-2]]
        question.encode("utf-8")
        for row in rows:
            row["text"].encode("utf-8")
        self.trace["render_sha256"] = sha256(prompt.encode("ascii")).hexdigest()
        if self.eligible is not None:
            self.trace["rendered_ids"] = [row["id"] for row in rows]
        return question, rows


def _text_node(evidence_id, identity, line):
    return TextNode(
        id_=evidence_id,
        text=line,
        metadata={IDENTITY: identity},
        text_template="{content}",
        excluded_llm_metadata_keys=[IDENTITY],
        excluded_embed_metadata_keys=[IDENTITY],
    )


class IndexArm(BaseRetriever):
    def __init__(self, evidence, *, dense, callback_manager):
        super().__init__(callback_manager=callback_manager)
        self.evidence = evidence
        self.dense = dense

    def _retrieve(self, query_bundle):
        if query_bundle.query_str != self.evidence.question:
            raise EvidenceUnavailable("Retrieval question changed")
        return self.evidence.ranked_nodes(self.dense)


class ApplicabilityFilter(BaseNodePostprocessor):
    _evidence: RequestEvidence = PrivateAttr()

    def __init__(self, evidence, callback_manager):
        super().__init__(callback_manager=callback_manager)
        self._evidence = evidence

    def _postprocess_nodes(self, nodes, query_bundle=None):
        if query_bundle is None or query_bundle.query_str != self._evidence.question:
            raise EvidenceUnavailable("Applicability question changed")
        return self._evidence.apply_policy(nodes)


class StructuredBridge(CustomLLM):
    _generate: Callable[[str], str] = PrivateAttr()
    _context_bytes: int = PrivateAttr()

    def __init__(self, generate, callback_manager, context_bytes=REQUEST_BYTES):
        super().__init__(callback_manager=callback_manager, completion_to_prompt=lambda text: text)
        self._generate = generate
        self._context_bytes = context_bytes

    @property
    def metadata(self):
        return LLMMetadata(
            context_window=self._context_bytes,
            num_output=MAX_OUTPUT,
            model_name="eka-framework-recording",
        )

    def complete(self, prompt, formatted=False, **kwargs):
        if not formatted or kwargs:
            raise CampaignFailure("forbidden")
        return CompletionResponse(text=self._generate(prompt))

    async def acomplete(self, *args, **kwargs):
        raise CampaignFailure("forbidden")

    def stream_complete(self, *args, **kwargs):
        raise CampaignFailure("forbidden")


def _synthesis_question(query_str="", **_):
    return frame_json(query_str)


def _synthesis_context(context_str="", **_):
    # SimpleSummarize supplies exactly one already-joined, truncated chunk.
    # Empty string is used by PromptHelper while counting template tokens.
    if context_str == "":
        return ""
    if type(context_str) is not list or len(context_str) != 1 or type(context_str[0]) is not str:
        raise ValueError("Incompatible framework context format")
    return context_str[0]


def _local_tokens(text):
    return list(text.encode("utf-8"))


def query_engine(evidence, generate):
    callbacks = CallbackManager([])
    bridge = StructuredBridge(generate, callbacks, evidence.context_bytes)
    fusion = QueryFusionRetriever(
        [
            IndexArm(evidence, dense=True, callback_manager=callbacks),
            IndexArm(evidence, dense=False, callback_manager=callbacks),
        ],
        llm=bridge,
        callback_manager=callbacks,
        mode=FUSION_MODES.RECIPROCAL_RANK,
        use_async=False,
        num_queries=1,
        similarity_top_k=evidence.depth,
    )
    synthesizer = SimpleSummarize(
        llm=bridge,
        callback_manager=callbacks,
        prompt_helper=PromptHelper.from_llm_metadata(bridge.metadata, tokenizer=_local_tokens),
        chat_prompt_helper=ChatPromptHelper.from_llm_metadata(
            bridge.metadata, tokenizer=_local_tokens
        ),
        text_qa_template=PromptTemplate(
            FRAME,
            function_mappings={
                "query_str": _synthesis_question,
                "context_str": _synthesis_context,
            },
        ),
    )
    return RetrieverQueryEngine(
        fusion,
        response_synthesizer=synthesizer,
        node_postprocessors=[ApplicabilityFilter(evidence, callbacks)],
        callback_manager=callbacks,
    )
