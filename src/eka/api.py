"""Loopback-only HTTP interface for the synthetic demo."""

import json
import os
import re
import sqlite3
from asyncio import timeout
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from hmac import compare_digest
from ipaddress import ip_address
from pathlib import Path
from subprocess import SubprocessError
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic.json_schema import SkipJsonSchema
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

from .campaign import HOSTED_QUERY_SECONDS, TOP_K, HostedRuntime
from .corpus import _principal_params
from .demo_session import (
    COOKIE,
    LIFETIME,
    OFFLINE_SAMPLES,
    DemoSessions,
    require_browser,
    sandbox_forward_peer,
)
from .development import DevelopmentRuntime
from .egress import CampaignFailure
from .embeddings import EmbeddingError, OfflineEmbedding
from .generation import OfflineGeneration
from .ingest import digest, unique_keys
from .knowledge import EMPLOYEE, KnowledgeEngine
from .local_rag import LOCAL_QUERY_SECONDS
from .portfolio_demo import (
    CORPUS,
    PORTFOLIO_TOP_K,
    PortfolioGuide,
    execution_profile,
    generate_passages,
    verify_selected_passages,
)
from .portfolio_hosted import PRINCIPAL as PORTFOLIO_PRINCIPAL
from .portfolio_hosted import PortfolioRuntime
from .portfolio_r2 import CONSENT_HEADER, MAX_QUESTION, PortfolioR2Runtime
from .portfolio_r3 import PortfolioR3Runtime
from .portfolio_scale import STRATEGY, ScaleRelease
from .portfolio_scale_live import MAX_CONTEXT, PortfolioScaleRuntime
from .query import (
    CONTEXT_CHUNKS,
    Evidence,
    GenerationUnavailable,
    InvalidGeneration,
    QueryResult,
    QueryService,
    evidence_payload,
)
from .retrieval import IndexUnavailable, RetrievalStrategy, VectorStore
from .safety import evidence_is_safe, screen, screen_question
from .sample_demo import SampleRuntime
from .sufficiency import terms
from .telemetry import event, request_id

DEADLINE_SECONDS = 15
PRODUCT_RECOVERY_QUERY_SECONDS = 30
MAX_ACTIVE = 4
MAX_BODY = 16 * 1024
UI = Path(__file__).with_name("ui")
ERRORS = {
    401: ("unauthenticated", "A valid demo credential is required."),
    409: ("follow_up_unavailable", "This follow-up is unavailable. Ask a new question."),
    403: ("forbidden", "Access is denied."),
    404: ("evidence_unavailable", "Evidence is unavailable."),
    405: ("method_not_allowed", "This method is unavailable."),
    413: ("body_too_large", "The request body exceeds 16 KiB."),
    422: ("invalid_request", "The request does not match the query schema."),
    429: ("quota_exceeded", "The request quota was exceeded."),
    502: ("invalid_upstream_response", "The response could not be processed."),
    503: ("unavailable", "The service is unavailable."),
    504: ("deadline_exceeded", "The request deadline was exceeded."),
}


class Health(BaseModel):
    status: Literal["alive"]


class Readiness(BaseModel):
    status: Literal["ready"]


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorEnvelope(BaseModel):
    request_id: UUID
    error: ErrorDetail


class QueryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Annotated[
        str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=2000)
    ]
    firmware: (
        Annotated[str, Field(strict=True, min_length=1, max_length=64)] | SkipJsonSchema[None]
    ) = None
    request_id: UUID | SkipJsonSchema[None] = None


@dataclass(frozen=True)
class DemoConfig:
    mode: str
    database: Path
    principal_id: str
    token: str = field(repr=False)
    allow_read: bool = True
    provider: Literal[
        "offline",
        "gemini",
        "gemini-development",
        "gemini-sample",
        "gemini-portfolio",
        "gemini-portfolio-r2",
        "gemini-portfolio-r3",
        "gemini-portfolio-scale",
    ] = "offline"
    browser_sessions: bool = False
    portfolio: bool = False
    portfolio_release: Path | None = None

    def __post_init__(self):
        if (
            self.mode not in {"demo", "test"}
            or self.provider
            not in {
                "offline",
                "gemini",
                "gemini-development",
                "gemini-sample",
                "gemini-portfolio",
                "gemini-portfolio-r2",
                "gemini-portfolio-r3",
                "gemini-portfolio-scale",
            }
            or (self.portfolio and self.provider != "offline")
            or (self.portfolio_release is not None and not self.portfolio)
            or (self.provider == "gemini-portfolio" and self.principal_id != PORTFOLIO_PRINCIPAL)
            or (
                self.provider
                in {"gemini-portfolio-r2", "gemini-portfolio-r3", "gemini-portfolio-scale"}
                and (self.principal_id != PORTFOLIO_PRINCIPAL or self.browser_sessions)
            )
            or _principal_params(self.principal_id) is None
            or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", self.token)
        ):
            raise ValueError(
                "Explicit demo/test mode, provider, demo principal and runtime token required"
            )

    @classmethod
    def from_env(cls):
        database = os.environ.get("EKA_DATABASE")
        if not database:
            raise ValueError("EKA_DATABASE is required")
        release = os.environ.get("EKA_PORTFOLIO_RELEASE")
        return cls(
            os.environ.get("EKA_MODE", ""),
            Path(database).resolve(),
            os.environ.get("EKA_DEMO_PRINCIPAL", ""),
            os.environ.get("EKA_DEMO_TOKEN", ""),
            provider=os.environ.get("EKA_PROVIDER", "offline"),
            browser_sessions=os.environ.get("EKA_BROWSER_SESSIONS") == "1",
            portfolio=os.environ.get("EKA_PORTFOLIO_DEMO") == "1",
            portfolio_release=Path(release) if release else None,
        )


def error_response(request, status, headers=None, *, message=None, code=None):
    default_code, default_message = ERRORS[status]
    return JSONResponse(
        {
            "request_id": request.state.request_id,
            "error": {"code": code or default_code, "message": message or default_message},
        },
        status_code=status,
        headers=headers,
    )


def responses(*statuses):
    return {
        status: {"model": ErrorEnvelope, "description": ERRORS[status][1]} for status in statuses
    }


def is_local_request(request, forward_peer=None):
    try:
        return (
            request.client is not None
            and (ip_address(request.client.host).is_loopback or request.client.host == forward_peer)
            and len(request.headers.getlist("host")) == 1
            and request.url.hostname in {"localhost", "127.0.0.1", "::1"}
        )
    except ValueError:
        return False


@contextmanager
def service_errors():
    try:
        yield
    except CampaignFailure as exc:
        if exc.reason == "follow_up_unavailable":
            raise HTTPException(409, "Ask a new question or reopen the previous answer.") from None
        if exc.reason in {"unsafe_input", "outside_scope", "r2_quota"}:
            raise
        status = {
            "forbidden": 403,
            "limit": 429,
            "exhausted": 429,
            "quota": 429,
            "protocol": 502,
            "timeout": 504,
        }.get(exc.reason, 503)
        raise HTTPException(status) from None
    except InvalidGeneration:
        raise HTTPException(502) from None
    except TimeoutError:
        raise HTTPException(504) from None
    except IndexUnavailable, sqlite3.Error, EmbeddingError, GenerationUnavailable:
        raise HTTPException(503) from None


async def read_query(request: Request) -> QueryBody:
    body = bytearray()
    try:
        async with timeout(max(0, request.state.deadline - monotonic())):
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY:
                    raise HTTPException(413)
                body.extend(chunk)
        media_type, *params = request.headers.get("content-type", "").lower().split(";")
        if media_type.strip() != "application/json" or any(
            param.strip().replace('"', "") != "charset=utf-8" for param in params
        ):
            raise HTTPException(422)
        # Reject duplicate keys, explicitly supplied nulls and alternate encodings.
        raw = json.loads(body.decode("utf-8"), object_pairs_hook=unique_keys)
        if type(raw) is not dict or any(value is None for value in raw.values()):
            raise HTTPException(422)
        if (
            request.app.state.r2
            and isinstance(raw.get("question"), str)
            and len(raw["question"]) > MAX_QUESTION
        ):
            raise HTTPException(422)
        return QueryBody.model_validate(raw)
    except TimeoutError:
        raise HTTPException(504) from None
    except ValueError, RecursionError, ClientDisconnect:
        raise HTTPException(422) from None


class LocalHTTPBoundary:
    def __init__(
        self,
        app,
        *,
        hosted=False,
        forward_peer=None,
        cloud_host=None,
        local_rag=False,
        recovery=None,
    ):
        self.app = app
        self.hosted = hosted
        self.forward_peer = forward_peer
        self.cloud_host = cloud_host
        self.active = 0
        self.local_rag = local_rag
        self.local_query_active = False
        self.live_recovery_active = False
        self.recovery = recovery

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        start = monotonic()
        request.state.request_id = str(uuid4())
        route = (
            "query"
            if scope["path"] in {"/v1/query", "/demo/query"}
            else "evidence"
            if scope["path"].startswith(("/v1/evidence/", "/demo/evidence/"))
            else "other"
        )
        hosted_query = self.hosted and route == "query"
        local_query = self.local_rag and scope["path"] == "/demo/query"
        live_recovery = (
            route == "query"
            and self.recovery is not None
            and (self.recovery.live or self.recovery.grounded)
        )
        product_recovery_query = scope["path"] == "/demo/query" and getattr(
            self.recovery, "product_recovery", False
        )
        duration = (
            PRODUCT_RECOVERY_QUERY_SECONDS
            if product_recovery_query
            else HOSTED_QUERY_SECONDS
            if hosted_query
            else LOCAL_QUERY_SECONDS
            if local_query
            else DEADLINE_SECONDS
        )
        request.state.deadline = start + duration
        bounded = route != "other"
        status = None
        expired = False
        withheld = None

        async def send_response(message):
            nonlocal status, expired, withheld
            if expired or withheld is not None:
                return
            if message["type"] == "http.response.start":
                if bounded and message["status"] < 400 and monotonic() >= request.state.deadline:
                    expired = True
                    return
                publish = getattr(request.state, "recovery_publish", None)
                if publish is not None and message["status"] < 400:
                    try:
                        publish()
                    except CampaignFailure as exc:
                        withheld = (
                            504 if exc.reason == "timeout" else 404 if route == "evidence" else 403
                        )
                        return
                    except IndexUnavailable:
                        withheld = 404 if route == "evidence" else 503
                        return
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Content-Security-Policy"] = (
                    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
                )
            await send(message)

        token = request_id.set(request.state.request_id)
        event("request", route=route)
        admitted = False
        recorded = False
        try:
            allowed_peer = (
                request.headers.getlist("host") == [self.cloud_host]
                if self.cloud_host is not None
                else is_local_request(request, self.forward_peer)
            )
            if not allowed_peer:
                await error_response(request, 403)(scope, receive, send_response)
                return
            if route == "query" and self.recovery is not None:
                try:
                    self.recovery.control.begin(request.state.request_id)
                except CampaignFailure as exc:
                    await error_response(request, 403 if exc.reason == "forbidden" else 429)(
                        scope, receive, send_response
                    )
                    return
                recorded = True
            if bounded:
                if (
                    self.active >= (1 if self.hosted else MAX_ACTIVE)
                    or (local_query and self.local_query_active)
                    or (live_recovery and self.live_recovery_active)
                ):
                    await error_response(request, 429)(scope, receive, send_response)
                    return
                self.active += 1
                if local_query:
                    self.local_query_active = True
                if live_recovery:
                    self.live_recovery_active = True
                admitted = True
            try:
                async with timeout(duration if hosted_query or local_query else None):
                    await self.app(scope, receive, send_response)
                if expired:
                    expired = False
                    await error_response(request, 504)(scope, receive, send_response)
                if withheld is not None:
                    rejection, withheld = withheld, None
                    await error_response(request, rejection)(scope, receive, send_response)
            except TimeoutError:
                if status is not None:
                    raise
                expired = False
                await error_response(request, 504)(scope, receive, send_response)
            except Exception:
                if status is not None:
                    raise
                expired = False
                await error_response(request, 503)(scope, receive, send_response)
        finally:
            if admitted:
                self.active -= 1
                if local_query:
                    self.local_query_active = False
                if live_recovery:
                    self.live_recovery_active = False
            if recorded:
                self.recovery.control.finish(request.state.request_id, status=status)
            event(
                "outcome",
                route=route,
                status=status,
                elapsed_ms=round((monotonic() - start) * 1000),
            )
            request_id.reset(token)


def create_app(
    config: DemoConfig | None = None,
    *,
    hosted: HostedRuntime | DevelopmentRuntime | PortfolioR2Runtime | None = None,
    forward_peer: str | None = None,
    cloud_host: str | None = None,
    knowledge: KnowledgeEngine | None = None,
    recovery=None,
):
    config = config if config is not None else DemoConfig.from_env()
    recovery_browser = recovery is not None and recovery.surface == "browser"
    if recovery is not None:
        from .framework_recovery import FrameworkRecovery

        if (
            type(recovery) is not FrameworkRecovery
            or config.browser_sessions
            or config.portfolio
            or config.provider != "offline"
            or config.principal_id != recovery.control.principal
            or config.database != recovery.database
            or any(value is not None for value in (hosted, knowledge, forward_peer, cloud_host))
        ):
            raise ValueError(
                "Framework recovery requires its explicit local recording configuration"
            )
    corrective_hosted = knowledge is not None and knowledge.hosted is not None
    local_rag = knowledge is not None and knowledge.local_rag is not None
    public_generation = knowledge.public_generation if knowledge is not None else None
    private_knowledge = corrective_hosted or public_generation is not None
    if knowledge is not None and (
        config.provider != "offline"
        or config.browser_sessions == private_knowledge
        or (private_knowledge and config.principal_id != PORTFOLIO_PRINCIPAL)
        or config.portfolio
        or hosted is not None
        or cloud_host is not None
        or (local_rag and public_generation is None and forward_peer is not None)
    ):
        raise ValueError("Corrective knowledge requires its private browser configuration")
    if cloud_host is not None and (
        config.provider != "offline"
        or not config.portfolio
        or config.portfolio_release is not None
        or config.browser_sessions
        or hosted is not None
        or forward_peer is not None
        or not re.fullmatch(r"[a-z0-9][a-z0-9-]*-[0-9]+\.us-central1\.run\.app", cloud_host)
    ):
        raise ValueError("Cloud ingress requires the canonical host and offline bearer mode")
    private_portfolio = {
        "gemini-portfolio-r2": PortfolioR2Runtime,
        "gemini-portfolio-r3": PortfolioR3Runtime,
        "gemini-portfolio-scale": PortfolioScaleRuntime,
    }.get(config.provider)
    r2 = private_portfolio is not None
    if hosted is not None and (
        (r2 and type(hosted) is not private_portfolio)
        or (not r2 and isinstance(hosted, PortfolioR2Runtime))
    ):
        raise ValueError("Private portfolio runtime requires its explicit provider configuration")
    if (
        config.provider == "gemini-portfolio" or r2 or private_knowledge
    ) and forward_peer is not None:
        sandbox = os.getenv("SANDBOX_NAME") or os.getenv("SANDBOX_VM_ID")
        try:
            valid_forward = sandbox == "eka-dev" and forward_peer == sandbox_forward_peer()
        except OSError, SubprocessError, ValueError:
            valid_forward = False
        if not valid_forward:
            raise ValueError("Private knowledge forwarding requires the exact eka-dev gateway")
    scale = ScaleRelease(config.portfolio_release) if config.portfolio_release else None
    guide = (scale or PortfolioGuide()) if config.portfolio else None
    sessions = (
        DemoSessions(
            config.principal_id,
            offline=config.provider == "offline" and knowledge is None,
            portfolio=config.portfolio,
        )
        if config.browser_sessions
        else None
    )
    if config.provider != "offline":
        if hosted is None:
            runtime = {
                "gemini": HostedRuntime,
                "gemini-development": DevelopmentRuntime,
                "gemini-sample": SampleRuntime,
                "gemini-portfolio": PortfolioRuntime,
                "gemini-portfolio-r2": PortfolioR2Runtime,
                "gemini-portfolio-r3": PortfolioR3Runtime,
                "gemini-portfolio-scale": PortfolioScaleRuntime,
            }[config.provider]
            hosted = runtime.from_env()
        embedding, generator = hosted.embedding, hosted.generation
    else:
        if hosted is not None:
            raise ValueError("Hosted runtime requires explicit Gemini selection")
        embedding, generator = OfflineEmbedding(), OfflineGeneration()
    released = hosted.campaign if isinstance(hosted, PortfolioScaleRuntime) else scale

    def current_build(store):
        if hosted is not None:
            return hosted.campaign.verify_index(store, embedding)
        if scale is not None:
            return scale.verify_index(store, embedding)
        return store.current_build(embedding)

    app = FastAPI(
        title="Enterprise Knowledge Assistant",
        version="1.5",
        docs_url=None,
        redoc_url=None,
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
    )
    app.add_middleware(
        LocalHTTPBoundary,
        hosted=hosted is not None or corrective_hosted,
        forward_peer=forward_peer,
        cloud_host=cloud_host,
        local_rag=local_rag or public_generation is not None,
        recovery=recovery,
    )
    app.state.r2 = r2
    bearer = HTTPBearer(auto_error=False)

    def principal(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        if (
            credentials is None
            or not credentials.credentials.isascii()
            or not compare_digest(credentials.credentials, config.token)
        ):
            event("authorization", outcome="unauthenticated")
            raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})
        if not config.allow_read:
            event("authorization", outcome="forbidden")
            raise HTTPException(403)
        event("authorization", outcome="allowed")
        return config.principal_id

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        status = exc.status_code if exc.status_code in ERRORS else 503
        return error_response(request, status, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return error_response(request, 422)

    @app.get("/healthz", response_model=Health)
    def health():
        return {"status": "alive"}

    @app.get("/readyz", response_model=Readiness, responses=responses(503))
    def ready():
        if recovery is not None:
            with service_errors():
                recovery.ready()
            return {"status": "ready"}
        if knowledge is not None:
            with service_errors():
                knowledge.ready()
            return {"status": "ready"}
        with service_errors(), VectorStore(config.database, read_only=True) as store:
            current_build(store)
            if r2:
                hosted.check_active()
        return {"status": "ready"}

    @app.post(
        "/v1/query",
        response_model=QueryResult,
        responses=responses(401, 403, 413, 422, 429, 502, 503, 504),
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": QueryBody.model_json_schema()}},
            }
        },
    )
    def query(
        request: Request,
        account: Annotated[str, Depends(principal)],
        body: Annotated[QueryBody, Depends(read_query)],
    ):
        if recovery_browser:
            return error_response(request, 403, message="Use the private browser for recording.")
        if r2:
            return error_response(
                request, 403, message="Use the private browser to consent to live AI processing."
            )
        return run_query(request, account, body)

    def selected_profile(request):
        if not request.url.path.startswith("/demo/"):
            return EMPLOYEE
        requested = request.headers.getlist("x-eka-profile")
        if len(requested) == 1 and requested[0] in knowledge.profiles:
            return requested[0]
        raise HTTPException(404 if request.method == "GET" else 422)

    def recovery_profile(request, *, optional=False):
        if not recovery.customer:
            return EMPLOYEE
        requested = request.headers.getlist("x-eka-profile")
        if not request.url.path.startswith("/demo/"):
            if requested and requested != [recovery.bearer_profile]:
                raise HTTPException(404 if request.method == "GET" else 403)
            return recovery.bearer_profile
        if optional and not requested:
            return EMPLOYEE
        if len(requested) != 1 or requested[0] not in recovery.control.scope.profiles:
            raise HTTPException(404 if request.method == "GET" else 422)
        return requested[0]

    def run_query(request, account, body):
        public_policy = recovery is not None and recovery.grounded
        if screen_question(body.question, public_policy=public_policy) or (
            body.firmware and screen(body.firmware)
        ):
            event("input_safety", outcome="blocked")
            return error_response(
                request,
                403,
                message=(
                    "Use a general question without personal, confidential or credential information."
                    if knowledge is not None
                    else "Use a technical support question without personal, confidential or credential information."
                ),
                code="unsafe_input" if r2 else None,
            )
        if recovery is not None:
            if recovery.customer:
                from .framework_recovery import CUSTOMER_QUESTION_LIMIT

                if len(body.question) > CUSTOMER_QUESTION_LIMIT:
                    raise HTTPException(422)
            session = recovery_session(request)[0] if recovery_browser else None
            name = recovery_profile(request)
            conversation = request.headers.getlist("x-eka-conversation")
            if conversation and (
                not recovery_browser
                or not recovery.natural_conversation
                or len(conversation) != 1
                or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", conversation[0])
            ):
                raise HTTPException(403)
            follow_up = request.headers.getlist("x-eka-follow-up")
            if follow_up and (
                not recovery_browser
                or not recovery.grounded
                or recovery.natural_conversation
                or len(follow_up) != 1
                or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", follow_up[0])
            ):
                raise HTTPException(403)
            with service_errors():
                answer = recovery.query(
                    account,
                    body.question,
                    body.firmware,
                    request.state.request_id,
                    request.state.deadline,
                    session=session,
                    name=name,
                    follow_up=follow_up[0] if follow_up else None,
                    conversation_key=conversation[0] if conversation else None,
                )
            request.state.recovery_publish = answer.publish
            if recovery_browser:
                return JSONResponse(
                    {
                        **jsonable_encoder(answer.result),
                        "outcome": answer.outcome,
                        "message": answer.message,
                        "answer_details": answer.details,
                        **(
                            {"follow_up_available": answer.follow_up_available}
                            if recovery.grounded
                            else {}
                        ),
                    }
                )
            if recovery.grounded:
                return JSONResponse(
                    jsonable_encoder(answer.result),
                    headers={"X-EKA-Answer-Outcome": answer.outcome},
                )
            return answer.result
        if knowledge is not None:
            name = selected_profile(request)
            with service_errors():
                answer = knowledge.query(
                    name,
                    account,
                    body.question,
                    request.state.request_id,
                    firmware=body.firmware,
                    browser=(request.headers.getlist(CONSENT_HEADER), request.state.deadline)
                    if request.url.path == "/demo/query"
                    else None,
                )
            if request.url.path == "/demo/query":
                return JSONResponse(
                    jsonable_encoder(
                        {
                            **jsonable_encoder(answer.result),
                            "outcome": answer.outcome,
                            "message": answer.message,
                            "answer_details": answer.details,
                        }
                    )
                )
            return answer.result
        related = []
        try:
            return evaluate_query(request, account, body, related)
        except CampaignFailure as exc:
            messages = {
                "unsafe_input": "Use a technical support question without personal, confidential or credential information.",
                "outside_scope": "This question is outside the reviewed support topics. Try a topic shown under Guided questions.",
                "r2_quota": "Fewer than two live provider attempts remain. Check the reset and grant expiry shown in Live usage.",
            }
            if exc.reason not in messages:
                raise
            if exc.reason == "unsafe_input":
                event("input_safety", outcome="blocked")
            return error_response(
                request,
                429 if exc.reason == "r2_quota" else 403,
                message=messages[exc.reason],
                code=exc.reason,
            )

    def evaluate_query(request, account, body, related):
        with service_errors(), VectorStore(config.database, read_only=True) as store:
            build = current_build(store)

            def guard():
                if store.current_build(embedding) != build:
                    raise IndexUnavailable("Index changed before provider dispatch")

            if r2:
                scope = hosted.browser_query(
                    account,
                    body.question,
                    body.firmware,
                    request.headers.getlist(CONSENT_HEADER),
                    build,
                    store,
                    request.state.deadline,
                )
            elif hosted is not None:
                scope = hosted.browser_query(
                    account, body.question, body.firmware, build, request.state.deadline, guard
                )
            else:
                scope = nullcontext()
            top_k = TOP_K if hosted is not None else CONTEXT_CHUNKS
            if guide is not None or released is not None:
                top_k = PORTFOLIO_TOP_K
            service = QueryService(
                store,
                embedding,
                generator,
                top_k=top_k,
                device_aware=getattr(hosted, "device_aware", False),
                strategy=STRATEGY
                if scale
                else getattr(hosted, "retrieval_strategy", RetrievalStrategy.DENSE),
                context_limit=MAX_CONTEXT if isinstance(hosted, PortfolioScaleRuntime) else None,
            )

            def guarded_selection(request, rows):
                if r2 and not rows:
                    return generate_passages(request, rows)
                scaled = isinstance(hosted, PortfolioScaleRuntime)
                return verify_selected_passages(
                    request,
                    rows,
                    generator.generate(request),
                    exact_identifiers=scaled,
                    products=hosted.campaign.products if scaled else None,
                    allow_supported_subset=scaled,
                    allow_comparison_completion=scaled,
                )

            def collect_related(rows):
                keywords = terms(body.question)
                matches = [
                    row
                    for row in rows
                    if len(keywords & terms(f"{row['title']} {row['excerpt']}")) >= 2
                ]
                related.extend(evidence_payload(row) for row in matches[:3])

            with scope:
                result = service.query(
                    account,
                    body.question,
                    firmware=body.firmware,
                    grounded_generation=(
                        scale.generate
                        if scale
                        else generate_passages
                        if guide
                        else guarded_selection
                        if isinstance(hosted, (PortfolioRuntime, PortfolioR2Runtime))
                        else None
                    ),
                    on_context=collect_related
                    if guide and request.url.path == "/demo/query"
                    else None,
                    order_context=released.order_context if released is not None else None,
                )
            body_json = jsonable_encoder(replace(result, request_id=request.state.request_id))
            visible = result.evidence
            if result.status == "abstained" and related:
                body_json["related"] = jsonable_encoder(related)
                visible = related
            ids = tuple(item.evidence_id for item in visible)
            current = store.revalidate(account, build, ids, firmware=body.firmware)
            if any(
                not evidence_is_safe(row) or evidence_payload(row) != item
                for row, item in zip(current, visible, strict=True)
            ):
                raise IndexUnavailable("Evidence changed before response")
            if r2:
                hosted.check_active()
        return JSONResponse(body_json)

    @app.get(
        "/v1/evidence/{evidence_id}",
        response_model=Evidence,
        responses=responses(401, 403, 404, 422, 503, 504),
    )
    def evidence(
        request: Request,
        response: Response,
        evidence_id: str,
        account: Annotated[str, Depends(principal)],
    ):
        if recovery is not None:
            if recovery_browser:
                raise HTTPException(403)
            return recording_evidence(request, account, evidence_id, response=response)
        if knowledge is not None:
            return knowledge_evidence(request, account, evidence_id)
        return read_evidence(account, evidence_id)

    def recording_evidence(request, account, evidence_id, *, response=None):
        name = recovery_profile(request)
        session = recovery_session(request)[0] if recovery_browser and recovery.customer else None
        with service_errors():
            try:
                epoch = (
                    recovery.control.authorize_evidence(account, name, session)
                    if recovery.customer
                    else None
                )
                item = recovery.evidence(account, evidence_id, name=name, session=session)
            except CampaignFailure, IndexUnavailable:
                item = None
        if item is None:
            raise HTTPException(404)
        if recovery.customer:

            def publish():
                recovery.control.authorize_evidence(account, name, session, epoch=epoch)

            request.state.recovery_publish = publish
        if recovery.customer:
            source = recovery.profiles[name].sources[item.document_id]
        if recovery_browser and recovery.customer:
            return JSONResponse(
                {
                    **jsonable_encoder(item),
                    "original_source": source["url"],
                    "source_license": source["license"],
                    "source_attribution": source.get("attribution"),
                    "source_revision": source.get("revision"),
                    "source_scope": source.get("scope"),
                    "source_modifications": source.get("modifications"),
                }
            )
        if response is not None and recovery.customer:
            from .knowledge_profiles import GITLAB_LICENSE, GITLAB_LICENSE_URL

            notice = "/data-notices.txt"
            license_url = GITLAB_LICENSE_URL if source["license"] == GITLAB_LICENSE else notice
            original = quote(source["url"], safe=":/?&=%#")
            response.headers["Link"] = (
                f'<{original}>; rel="cite-as", <{license_url}>; rel="license", '
                f'<{notice}>; rel="describedby"'
            )
            for field in ("attribution", "revision", "modifications"):
                if value := source.get(field):
                    response.headers["X-EKA-Source-" + field.title()] = quote(value, safe=" ")
        return item

    def knowledge_evidence(request, account, evidence_id):
        name = selected_profile(request)
        with service_errors():
            try:
                found = knowledge.evidence(
                    name, account, evidence_id, browser=request.url.path.startswith("/demo/")
                )
            except IndexUnavailable:
                found = None
        if found is None:
            raise HTTPException(404)
        item, source = found
        if request.url.path.startswith("/demo/"):
            return JSONResponse(
                {
                    **jsonable_encoder(item),
                    "original_source": source["url"],
                    "source_license": source["license"],
                    "source_attribution": source.get("attribution"),
                    "source_revision": source.get("revision"),
                    "source_modifications": source.get("modifications"),
                    "source_scope": source.get("scope"),
                }
            )
        return item

    def read_evidence(account, evidence_id, *, browser=False):
        with service_errors(), VectorStore(config.database, read_only=True) as store:
            if r2:
                hosted.check_active()
            try:
                build = current_build(store)
            except IndexUnavailable:
                raise HTTPException(404) from None
            row = store.indexed_evidence(account, evidence_id)
            if row is None or not evidence_is_safe(row):
                raise HTTPException(404)
            payload = jsonable_encoder(evidence_payload(row))
            if browser and released and (reviewed := released.by_id.get(row["document_id"])):
                payload["original_source"] = reviewed["source_url"]
            try:
                unchanged = store.revalidate(
                    account, build, (evidence_id,), check_firmware=False
                ) == [row]
            except IndexUnavailable:
                raise HTTPException(404) from None
            if not unchanged:
                raise HTTPException(404)
            if r2:
                hosted.check_active()
        return JSONResponse(payload)

    if sessions is not None:

        def browser_principal(request: Request):
            require_browser(request)
            account = sessions.identity(request)
            if account is None:
                raise HTTPException(401)
            if not config.allow_read:
                raise HTTPException(403)
            return account

        @app.get("/demo/session", include_in_schema=False)
        def browser_session(request: Request):
            require_browser(request)
            return sessions.describe(sessions.identity(request))

        @app.post("/demo/session", include_in_schema=False)
        def select_role(request: Request, role: str | None = None):
            require_browser(request)
            role = role if role is not None else sessions.identity(request) or sessions.default
            response = JSONResponse(sessions.describe(role))
            response.set_cookie(
                COOKIE,
                sessions.issue(role),
                max_age=LIFETIME,
                httponly=True,
                samesite="strict",
                secure=request.url.scheme == "https",
                path="/demo",
            )
            return response

        @app.post("/demo/query", include_in_schema=False)
        def browser_query(
            request: Request,
            account: Annotated[str, Depends(browser_principal)],
            body: Annotated[QueryBody, Depends(read_query)],
        ):
            return run_query(request, account, body)

        @app.get("/demo/evidence/{evidence_id}", include_in_schema=False)
        def browser_evidence(
            request: Request, evidence_id: str, account: Annotated[str, Depends(browser_principal)]
        ):
            if knowledge is not None:
                return knowledge_evidence(request, account, evidence_id)
            return read_evidence(account, evidence_id, browser=True)

    def recovery_session(request):
        signed = request.cookies.get(COOKIE, "")
        if not signed:
            raise HTTPException(401)
        _, expiry, _, _ = signed.split(".", maxsplit=3)
        return digest(signed), int(expiry)

    if cloud_host is not None or r2 or private_knowledge or recovery_browser:
        private_runtime = public_generation or (knowledge.hosted if corrective_hosted else hosted)
        private_sessions = (
            DemoSessions(config.principal_id, offline=False)
            if r2 or private_knowledge or recovery_browser
            else None
        )

        def browser_bearer(request: Request):
            presented = request.headers.getlist("x-eka-access")
            return principal(
                HTTPAuthorizationCredentials(scheme="Bearer", credentials=presented[0])
                if len(presented) == 1
                else None
            )

        def cloud_browser_principal(request: Request):
            if private_sessions is not None:
                require_browser(request)
                account = private_sessions.identity(request)
                if account is not None and config.allow_read:
                    if recovery_browser:
                        with service_errors():
                            recovery.control.check_session(recovery_session(request)[0])
                    return account
                if public_generation is not None or recovery_browser:
                    raise HTTPException(401)
            return browser_bearer(request)

        if private_sessions is not None:

            @app.post("/demo/access", include_in_schema=False)
            def sign_in(request: Request):
                require_browser(request)
                account = browser_bearer(request)
                signed = private_sessions.issue(account)
                with service_errors():
                    if recovery_browser:
                        session = digest(signed)
                        recovery.control.sign_in(session)
                        if recovery.grounded:
                            recovery.reset_conversation(session)
                        response = JSONResponse(
                            recovery.control.summary(
                                session, recovery_profile(request, optional=True)
                            )
                        )
                    else:
                        response = JSONResponse(private_runtime.usage_summary())
                response.set_cookie(
                    COOKIE,
                    signed,
                    max_age=LIFETIME,
                    httponly=True,
                    samesite="strict",
                    secure=request.url.scheme == "https",
                    path="/demo",
                )
                return response

            @app.get("/demo/usage", include_in_schema=False)
            def live_usage(
                request: Request, account: Annotated[str, Depends(cloud_browser_principal)]
            ):
                with service_errors():
                    if recovery_browser:
                        session = recovery_session(request)[0]
                        before = recovery.control.epoch
                        result = recovery.control.summary(
                            session, recovery_profile(request, optional=True)
                        )
                        if recovery.grounded and recovery.control.epoch != before:
                            recovery.reset_conversation(session)
                        return result
                    return private_runtime.usage_summary()

            if recovery_browser and recovery.grounded:

                @app.post("/demo/conversation/reset", include_in_schema=False)
                def reset_recovery_conversation(
                    request: Request,
                    account: Annotated[str, Depends(cloud_browser_principal)],
                ):
                    with service_errors():
                        recovery.reset_conversation(recovery_session(request)[0])
                    return {"reset": True}

                @app.post("/demo/logout", include_in_schema=False)
                def logout_recovery(
                    request: Request,
                    account: Annotated[str, Depends(cloud_browser_principal)],
                ):
                    with service_errors():
                        recovery.reset_conversation(recovery_session(request)[0], logout=True)
                    response = JSONResponse({"signed_out": True})
                    response.delete_cookie(COOKIE, path="/demo")
                    return response

            if recovery_browser:
                # The usage route is also the browser's server-owned consent status endpoint.
                @app.post("/demo/consent", include_in_schema=False)
                def recovery_consent(
                    request: Request,
                    grant: bool,
                    account: Annotated[str, Depends(cloud_browser_principal)],
                ):
                    session, expiry = recovery_session(request)
                    name = recovery_profile(request)
                    with service_errors():
                        revisions = request.headers.getlist("x-eka-processing-scope")
                        before = recovery.control.epoch
                        recovery.control.consent(
                            session,
                            expiry,
                            grant,
                            name,
                            processing=revisions[0] if len(revisions) == 1 else None,
                        )
                        if recovery.grounded and recovery.control.epoch != before:
                            recovery.reset_conversation(session)
                        return recovery.control.summary(session, name)

        async def read_browser_query(
            request: Request,
            account: Annotated[str, Depends(cloud_browser_principal)],
        ) -> QueryBody:
            if (
                recovery_browser
                and recovery.grounded
                and not request.headers.getlist(
                    "x-eka-conversation" if recovery.natural_conversation else "x-eka-follow-up"
                )
            ):
                with service_errors():
                    await run_in_threadpool(
                        recovery.reset_conversation, recovery_session(request)[0]
                    )
            return await read_query(request)

        @app.post("/demo/query", include_in_schema=False)
        def cloud_browser_query(
            request: Request,
            account: Annotated[str, Depends(cloud_browser_principal)],
            body: Annotated[QueryBody, Depends(read_browser_query)],
        ):
            return run_query(request, account, body)

        @app.get("/demo/evidence/{evidence_id}", include_in_schema=False)
        def cloud_browser_evidence(
            request: Request,
            evidence_id: str,
            account: Annotated[str, Depends(cloud_browser_principal)],
        ):
            if recovery_browser:
                return recording_evidence(request, account, evidence_id)
            if private_knowledge:
                return knowledge_evidence(request, account, evidence_id)
            return read_evidence(account, evidence_id, browser=True)

    @app.get("/", include_in_schema=False)
    def page():
        return FileResponse(UI / "index.html", media_type="text/html")

    @app.get("/demo/samples", include_in_schema=False)
    def samples():
        if recovery is not None:
            return recovery.samples()
        if knowledge is not None:
            from .knowledge_profiles import SCENARIOS

            if public_generation is not None:
                from .knowledge_anthropic import MAX_QUESTION as PUBLIC_KNOWLEDGE_MAX_QUESTION

                return {
                    "mode": "knowledge-" + public_generation.mode,
                    "scenarios": [
                        {
                            **scenario,
                            "execution": public_generation.mode,
                            "provider_processing": scenario["id"]
                            in public_generation.scope.profiles,
                            "profile": {
                                **execution_profile(
                                    public_generation.index_embedding
                                    if scenario["id"] in getattr(public_generation, "indexes", {})
                                    else knowledge.embedding
                                ),
                                "generation": public_generation.model_name,
                                "generation_provider": public_generation.provider_name,
                            },
                        }
                        for scenario in SCENARIOS
                    ],
                    "bearer_browser": True,
                    "external_consent": public_generation.disclosure,
                    "provider_name": public_generation.provider_name,
                    "consent_optional": True,
                    "max_question": PUBLIC_KNOWLEDGE_MAX_QUESTION,
                }
            if not corrective_hosted:
                return {"mode": "knowledge-" + knowledge.mode, "scenarios": SCENARIOS}
            from .knowledge_hosted import MAX_QUESTION as CORRECTIVE_MAX_QUESTION

            scenarios = []
            for scenario in SCENARIOS:
                _, provider, mode = knowledge.execution_profile(scenario["id"], True)
                model = (
                    private_runtime.grant.routing.routine_model
                    if scenario["id"] in private_runtime.indexes
                    else None
                )
                provider_profile = execution_profile(provider, model)
                if model and mode == "simulated":
                    provider_profile["generation_provider"] = "recorded Gemini response"
                scenarios.append(
                    {
                        **scenario,
                        "execution": mode,
                        "provider_processing": scenario["id"] in private_runtime.indexes,
                        "profile": provider_profile,
                    }
                )
            return {
                "mode": "knowledge-" + knowledge.mode,
                "scenarios": scenarios,
                "bearer_browser": True,
                "external_consent": private_runtime.disclosure,
                "max_question": CORRECTIVE_MAX_QUESTION,
            }
        if r2:
            return {
                "mode": "hosted-free-form",
                "scenarios": hosted.scenarios,
                "bearer_browser": True,
                "external_consent": hosted.disclosure,
                "max_question": MAX_QUESTION,
            }
        if isinstance(hosted, PortfolioRuntime):
            return {"mode": "hosted", "scenarios": hosted.campaign.scenarios}
        if guide is not None:
            return {
                "mode": "offline",
                "scenarios": guide.scenarios,
                "bearer_browser": bool(cloud_host),
            }
        if isinstance(hosted, DevelopmentRuntime):
            labels = {
                "timer-start": "Start the training timer",
                "timer-abstain": "Abstain when a fact is missing",
                "reed-handoff": "Answer with two sources",
                "reed-missing-fact": "Abstain when a fact is missing",
                "reed-conflicting": "Abstain when sources disagree",
            }
            return [
                {
                    "label": labels[row["id"]],
                    "question": row["question"],
                    "firmware": row["firmware"],
                    "mode": "hosted",
                }
                for row in hosted.campaign.cases["development"]
                if row["id"] in labels and row["principal"] == config.principal_id
            ]
        if hosted is not None:
            case = hosted.campaign.manifest["browser_demo"]
            return (
                [
                    {
                        "label": "Answer with a citation",
                        "question": case["question"],
                        "firmware": case["firmware"],
                        "mode": "hosted",
                    }
                ]
                if case["principal"] == config.principal_id
                else []
            )
        return OFFLINE_SAMPLES

    @app.get("/demo/profile", include_in_schema=False)
    def profile():
        if recovery is not None:
            details = execution_profile(recovery.transport.index_embedding)
            details.update(
                generation="LlamaIndex SimpleSummarize",
                generation_provider=(
                    recovery.control.live.provider_name
                    if recovery.live
                    else "Gemini-shaped recording"
                ),
            )
            return details
        if knowledge is not None:
            details = execution_profile(knowledge.embedding)
            if local_rag:
                details.update(
                    generation=knowledge.local_rag.model.name, generation_provider="Local CPU"
                )
            return details
        return execution_profile(embedding, generator.model if hosted is not None else None)

    if (
        knowledge is not None
        or recovery is not None
        or guide is not None
        or isinstance(hosted, (PortfolioRuntime, PortfolioR2Runtime))
    ):

        @app.get("/data-notices.txt", include_in_schema=False)
        def data_notices():
            if recovery is not None:
                if recovery.customer:
                    from .knowledge_profiles import NOTICES, public_notices

                    return PlainTextResponse(
                        public_notices(recovery.control.live.provider_name)
                        if recovery.live
                        else NOTICES
                    )
                return PlainTextResponse("Synthetic badge issuance and return fixture (P1 S02).\n")
            if knowledge is not None:
                from .knowledge_profiles import NOTICES, public_notices

                return PlainTextResponse(
                    public_notices(public_generation.provider_name)
                    if public_generation is not None
                    else NOTICES
                )
            if released is not None:
                return PlainTextResponse(released.source_notices())
            return FileResponse(CORPUS / "data-notices.txt", media_type="text/plain")

    @app.get("/ui.js", include_in_schema=False)
    def script():
        return FileResponse(UI / "ui.js", media_type="text/javascript")

    @app.get("/ui.css", include_in_schema=False)
    def style():
        return FileResponse(UI / "ui.css", media_type="text/css")

    return app
