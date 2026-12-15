"""Optional framework implementations for the experiment's rank-fusion seam."""


def langchain_fusion():
    from langchain_classic.retrievers.ensemble import EnsembleRetriever
    from langchain_core.documents import Document
    from langchain_core.runnables import RunnableLambda

    # Only the public fusion operation is used. The framework receives stable
    # chunk IDs and ordering, without query, passage or authorization metadata.
    unused = RunnableLambda(lambda _: [])
    ensemble = EnsembleRetriever(retrievers=[unused, unused], weights=[1, 1], c=60, id_key="id")

    def fuse(dense, sparse, limit):
        channels = [
            [Document(page_content="", metadata={"id": chunk}) for _, chunk in ranking]
            for ranking in (dense, sparse)
        ]
        ordered = ensemble.weighted_reciprocal_rank(channels)[:limit]
        # The API returns order only. Map it to decreasing scores because EKA
        # uses the score as a secondary sort key when reranking.
        return [(1 / rank, doc.metadata["id"]) for rank, doc in enumerate(ordered, 1)]

    return fuse


def llamaindex_fusion():
    """Source-reviewed optional variant. Import requires a separately reviewed environment."""
    from llama_index.core.callbacks import CallbackManager
    from llama_index.core.llms.mock import MockLLM
    from llama_index.core.retrievers import BaseRetriever
    from llama_index.core.retrievers.fusion_retriever import (
        FUSION_MODES,
        QueryFusionRetriever,
    )
    from llama_index.core.schema import NodeWithScore, TextNode

    class RankedNodes(BaseRetriever):
        def __init__(self, ranking, callbacks):
            super().__init__(callback_manager=callbacks)
            # LlamaIndex hashes node content to combine repeated nodes. Use the
            # opaque chunk ID as both content and identity.
            self.nodes = [
                NodeWithScore(node=TextNode(id_=chunk, text=chunk), score=1 / rank)
                for rank, (_, chunk) in enumerate(ranking, 1)
            ]

        def _retrieve(self, query_bundle):
            return self.nodes

    def fuse(dense, sparse, limit):
        callbacks = CallbackManager([])
        retriever = QueryFusionRetriever(
            [RankedNodes(dense, callbacks), RankedNodes(sparse, callbacks)],
            llm=MockLLM(callback_manager=callbacks),
            callback_manager=callbacks,
            mode=FUSION_MODES.RECIPROCAL_RANK,
            similarity_top_k=limit,
            num_queries=1,
            use_async=False,
        )
        return [(node.get_score(), node.node.node_id) for node in retriever.retrieve("offline")]

    return fuse
