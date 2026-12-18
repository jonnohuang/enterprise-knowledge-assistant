"""Standard paid Vertex AI using the existing guarded framework dispatch path."""

import os
import re
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import Field

from .anthropic_runtime import _sandbox_only
from .egress import CampaignFailure
from .embeddings import EmbeddingError, normalize
from .framework_gemini import (
    FrameworkGeminiScope,
    FrameworkPaidUsage,
    PaidGeminiWire,
    valid_generation_version,
)
from .framework_live_authorization import (
    APPROVED_LIVE_SCOPE_SHA256,
    APPROVED_VERTEX_PROVENANCE_SHA256,
    APPROVED_VERTEX_SCOPE_SHA256,
)
from .framework_pipeline import frame_json, strict_json
from .framework_profiles import HOSTED_SHA256
from .framework_vertex_index import PROFILE as VERTEX_PROFILE
from .framework_vertex_index import PROJECT, verified_provenance
from .gemini_http import _curl_value, _sandbox_proxy, _start_bounded_request, check_curl
from .ingest import digest
from .knowledge import ROUTINE
from .knowledge_anthropic import open_scope
from .portfolio_hosted import PROFILE

VERTEX_RESERVATION_FLOORS = (300, 550, 3300)


class VertexScope(FrameworkGeminiScope):
    provider: Literal["vertex-ai"]
    # An exact pinned Vertex grant may select first-authorized-response binding.
    model_version: str | None
    embedding_input_rate: int = Field(ge=VERTEX_RESERVATION_FLOORS[0])
    generation_input_rate: int = Field(ge=VERTEX_RESERVATION_FLOORS[1])
    generation_output_rate: int = Field(ge=VERTEX_RESERVATION_FLOORS[2])
    project: str = Field(pattern=r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
    generation_location: Literal["us"]
    embedding_location: Literal["us-central1"]
    embedding_version_id: str | None = Field(default=None, min_length=1, max_length=128)
    provenance_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    cumulative_nano_usd: int = Field(gt=0, le=10_000_000_000)

    def endpoint(self, model, method):
        # Keep the shared ledger's logical embedContent operation.
        if (model, method) == (PROFILE.name, "embedContent"):
            method = "predict"
            host = "us-central1-aiplatform.googleapis.com"
            location = self.embedding_location
        elif (model, method) == (ROUTINE, "generateContent"):
            host = "aiplatform.us.rep.googleapis.com"
            location = self.generation_location
        else:
            raise CampaignFailure("forbidden")
        return (
            f"https://{host}/v1/projects/{self.project}"
            f"/locations/{location}/publishers/google/models/{model}:{method}"
        )


def prediction(data):
    if type(data) is not dict or type(data.get("predictions")) is not list:
        raise CampaignFailure("protocol")
    try:
        (item,) = data["predictions"]
        result = item["embeddings"]
        stats = result["statistics"]
        count = stats["token_count"]
        if type(count) not in (float, int) or not 0 < count <= 2048 or int(count) != count:
            raise ValueError
        return result, int(count)
    except KeyError, TypeError, ValueError:
        raise CampaignFailure("protocol") from None


class PaidVertexWire(PaidGeminiWire):
    disclosure = "eka-customer-framework-vertex-paid"
    provider_name = "Google Cloud Vertex AI (Gemini)"
    execution = "framework-vertex-live"
    usage_provider = "vertex-ai"

    def index_binding(self):
        return VERTEX_PROFILE.version, self.verified_indexes

    @classmethod
    def open(cls, path, indexes):
        if APPROVED_VERTEX_SCOPE_SHA256 is None or APPROVED_LIVE_SCOPE_SHA256 is not None:
            raise ValueError("No exclusive Vertex AI grant is published")
        _sandbox_only()
        scope = open_scope(
            path,
            disclosure=cls.disclosure,
            workspace="eka-development-original",
            terms="vertex-standard-cloud-reviewed-public",
            schema=VertexScope,
            expected_sha256=APPROVED_VERTEX_SCOPE_SHA256,
        )
        shared = Path.home() / ".local/share/eka/eka23-development"
        checksums = verified_provenance(
            indexes, APPROVED_VERTEX_PROVENANCE_SHA256, scope.embedding_version_id
        )
        if (
            scope.provenance_sha256 != APPROVED_VERTEX_PROVENANCE_SHA256
            or scope.project != PROJECT
            or scope.index_checksums != checksums
            or set(scope.profiles) != set(HOSTED_SHA256)
            or Path(scope.paid_state) != shared.resolve()
            or len({(p.surface, p.profile) for p in scope.prompts}) != len(scope.prompts)
        ):
            raise ValueError("Vertex provenance, profiles or shared ledger mismatch")
        _sandbox_proxy()
        check_curl()

        def start(url, encoded, deadline, dispatch):
            # Resolve only the scoped sandbox substitution handle, never ambient ADC.
            handle = credential_handle(scope)
            config = (
                f"url = {_curl_value(url)}\n"
                'header = "Content-Type: application/json"\n'
                f'header = "Authorization: Bearer {handle}"\n'
                f"data-binary = {_curl_value(encoded)}\n"
            )
            return _start_bounded_request(
                ["--proxy", _sandbox_proxy(), "--noproxy", ""],
                config.encode("ascii"),
                deadline,
                dispatch,
            )

        return cls(
            scope,
            path,
            APPROVED_VERTEX_SCOPE_SHA256,
            FrameworkPaidUsage(shared, require_existing=True),
            start,
            verified_indexes=checksums,
        )

    def __init__(self, scope, path, scope_digest, usage, start, *, verified_indexes):
        self.verified_indexes = verified_indexes
        super().__init__(scope, path, scope_digest, usage, start)

    def active(self):
        super().active()
        credential_handle(self.scope)

    def request_url(self, model, method):
        return self.scope.endpoint(model, method)

    def embedding_payload(self, data):
        return {
            "instances": [
                {"content": data["content"]["parts"][0]["text"], "task_type": data["taskType"]}
            ],
            "parameters": {
                "outputDimensionality": data["outputDimensionality"],
                "autoTruncate": False,
            },
        }

    def _valid_generation_scope(self):
        return self.scope.model_version is None or super()._valid_generation_scope()

    def _prior_generations(self, db, *, before=None):
        rows = db.execute(
            """SELECT a.version, a.outcome FROM framework_paid_link l
               JOIN development_attempt a ON l.attempt_id=a.id
               WHERE l.reference=? AND l.stage='generation' AND (? IS NULL OR a.id<?)
               ORDER BY a.id""",
            (self.scope.reference, before, before),
        ).fetchall()
        if not rows:
            return None
        version = rows[0][0]
        if not valid_generation_version(version) or any(row != (version, "ok") for row in rows):
            raise CampaignFailure("protocol")
        return version

    def _check_generation_admission(self, db):
        if self.scope.model_version is None:
            # The reservation transaction sees an unfinished generation as a linked row
            # with no successful version. This also fences worker restarts and other surfaces.
            self._prior_generations(db)

    def _check_reply_version(self, data, stage, attempt):
        if stage == "embedding":
            super()._check_reply_version(data, stage, attempt)
            expected = (
                self.scope.endpoint(PROFILE.name, "embedContent")
                .split("/v1/")[1]
                .removesuffix(":predict")
            )
            if data.get("model", expected) != expected:
                raise CampaignFailure("protocol")
            if data.get("modelVersionId") != self.scope.embedding_version_id:
                raise CampaignFailure("protocol")
            return None

        version = data.get("modelVersion")
        if self.scope.model_version is not None:
            super()._check_reply_version(data, stage, attempt)
            return version
        if not valid_generation_version(version):
            raise CampaignFailure("protocol")
        with closing(self.usage.connect()) as db:
            if db.execute(
                """SELECT launch_state FROM framework_paid_link
                   WHERE attempt_id=? AND reference=? AND stage='generation'""",
                (attempt, self.scope.reference),
            ).fetchone() != ("started",):
                raise CampaignFailure("protocol")
            prior = self._prior_generations(db, before=attempt)
        if prior is not None and version != prior:
            raise CampaignFailure("protocol")
        # PaidGeminiWire commits version, outcome and spend together in finish()
        # before returning the response, so the first row is the durable binding.
        return version

    def read_usage(self, data, embedding):
        if not embedding:
            return super().read_usage(data, embedding)
        _, count = prediction(data)
        return count, 0

    def send(self, attempt, url, encoded, deadline, flight, dispatch):
        status, body = super().send(attempt, url, encoded, deadline, flight, dispatch)
        if status != 200 or flight.stage != "embedding":
            return status, body
        # Settle reported usage before rejecting unusable vectors.
        data = strict_json(body)
        result, count = prediction(data)
        if (
            result["statistics"].get("truncated") is not False
            or type(result.get("values")) is not list
        ):
            raise CampaignFailure("protocol")
        try:
            values = result["values"]
            normalize(values, PROFILE.dimension)
        except KeyError, TypeError, EmbeddingError:
            raise CampaignFailure("protocol") from None
        return status, frame_json(
            {
                "embedding": {"values": values},
                "usageMetadata": {"promptTokenCount": count},
            }
        )


def credential_handle(scope):
    if any(
        os.getenv(k) for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS")
    ):
        raise CampaignFailure("forbidden")
    handle = os.getenv("EKA_VERTEX_ACCESS_TOKEN", "")
    if (
        not re.fullmatch(r"sbx-cs-[A-Za-z0-9_-]{1,121}", handle)
        or digest(handle) != scope.credential_binding
    ):
        raise CampaignFailure("forbidden")
    return handle
