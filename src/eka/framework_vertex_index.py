"""Identity of the separately migrated Vertex index release."""

from hashlib import sha256

from .embeddings import EmbeddingProfile
from .framework_pipeline import strict_json
from .framework_profiles import HOSTED_SHA256, LOCK_SHA256

REFERENCE = "eka-vertex-index-migration-7832543330"
PROJECT = "gen-lang-client-0921835702"
LOCATION = "us-central1"
PROFILE = EmbeddingProfile("gemini-embedding-001", 768, "vertex-us-central1-7832543330")


class VertexIndexEmbedding:
    profile = PROFILE


def verified_provenance(indexes, pinned_digest, model_version_id):
    if pinned_digest is None:
        raise ValueError("No completed Vertex index provenance is pinned")
    raw = (indexes / "vertex-provenance.json").read_bytes()
    if sha256(raw).hexdigest() != pinned_digest:
        raise ValueError("The Vertex index provenance differs from the pinned release")
    manifest = strict_json(raw)
    if (
        manifest["authority"] != REFERENCE
        or manifest["project"] != PROJECT
        or manifest["location"] != LOCATION
        or manifest["model"] != PROFILE.name
        or manifest["dimension"] != PROFILE.dimension
        or manifest["embedding_profile"] != PROFILE.version
        or manifest["task_type"] != "RETRIEVAL_DOCUMENT"
        or manifest["model_version_id"] != model_version_id
        or manifest.get("data_notices_sha256")
        != sha256((indexes / "data-notices.txt").read_bytes()).hexdigest()
        or manifest["profile_lock_sha256"] != LOCK_SHA256
        or manifest["source_index_sha256"] != HOSTED_SHA256
        or manifest["counts"] != {"employee-knowledge": 3677, "wix-support": 470}
        or manifest["index_sha256"].keys() != HOSTED_SHA256.keys()
        or any(manifest["index_sha256"][key] == HOSTED_SHA256[key] for key in HOSTED_SHA256)
    ):
        raise ValueError(
            "The Vertex index manifest does not identify the completed same-backend migration"
        )
    return manifest["index_sha256"]
