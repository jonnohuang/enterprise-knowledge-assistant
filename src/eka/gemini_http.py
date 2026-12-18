"""Bounded Gemini Developer API transport for the isolated synthetic smoke."""

import json
import re
import subprocess
from base64 import b64decode
from dataclasses import asdict, dataclass, field
from os import getenv
from tempfile import TemporaryFile
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from .embeddings import EmbeddingError, EmbeddingProfile, normalize
from .hosted import (
    EMBEDDING_PROFILE,
    GENERATION_MODEL,
    MAX_OUTPUT_TOKENS,
    RECOVERY_INSTRUCTION,
    EmbeddingRequest,
    HostedFailure,
    TransportResponse,
    request_timeout_seconds,
)
from .query import InvalidGeneration, _validate_draft

LIVE_EMBEDDING_PROFILE = EmbeddingProfile(
    EMBEDDING_PROFILE.name,
    EMBEDDING_PROFILE.dimension,
    "gemini-developer-v1beta-retrieval-smoke-r1",
)
_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta"
SANDBOX_PLACEHOLDER_PREFIX = "sbx-cs-"
_MAX_REQUEST_BYTES = 4096
_MAX_RESPONSE_BYTES = 65536
_MAX_ATTEMPTS = 3
_DRAFT_SCHEMA = {
    "type": "object",
    "required": ["claims", "abstention_reason"],
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["text", "evidence_ids"],
                "properties": {
                    "text": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "abstention_reason": {"type": ["string", "null"]},
    },
}


@dataclass(frozen=True, slots=True)
class SmokeLimits:
    """Operator-approved upper bounds and conservative rates in nano-USD/token."""

    embedding_input: int
    generation_input: int
    embedding_rate: int
    generation_input_rate: int
    generation_output_rate: int
    spend: int

    def __post_init__(self):
        values = (
            self.embedding_input,
            self.generation_input,
            self.embedding_rate,
            self.generation_input_rate,
            self.generation_output_rate,
            self.spend,
        )
        if (
            any(type(value) is not int or value <= 0 for value in values)
            or self.embedding_input > 2048
            or self.generation_input > 8192
        ):
            raise ValueError("Invalid approved Gemini limits")
        required_spend = (
            2 * self.embedding_input * self.embedding_rate
            + self.generation_input * self.generation_input_rate
            + MAX_OUTPUT_TOKENS * self.generation_output_rate
        )
        if self.spend < required_spend:
            raise ValueError("Approved Gemini spend cap cannot cover the smoke")


@dataclass
class SmokeUsage:
    attempts: int = 0
    reserved_tokens: int = 0
    reserved_nano_usd: int = 0
    embedding_input_reserved: int = 0
    generation_input_reported: int = 0
    generation_output_reported: int = 0

    def reserve(self, input_tokens, output_tokens, cost, spend_limit):
        tokens = input_tokens + output_tokens
        if (
            self.attempts >= _MAX_ATTEMPTS
            or self.reserved_tokens + tokens > 100_000
            or self.reserved_nano_usd + cost > spend_limit
        ):
            raise HostedFailure("limit")
        self.attempts += 1
        self.reserved_tokens += tokens
        self.reserved_nano_usd += cost


def check_curl():
    """Require curl's streaming response-size enforcement (8.4 or newer)."""
    try:
        result = subprocess.run(
            ["curl", "--disable", "--version"],
            capture_output=True,
            timeout=2,
            check=True,
        )
        match = re.match(rb"curl (\d+)\.(\d+)\.", result.stdout)
        if match and tuple(map(int, match.groups())) >= (8, 4):
            return
    except OSError, subprocess.SubprocessError:
        pass
    raise ValueError("Gemini smoke requires curl 8.4 or newer")


def wire_instruction(instruction):
    if instruction == RECOVERY_INSTRUCTION:
        return instruction
    return (
        f"{instruction} Copy each cited excerpt verbatim, including "
        "punctuation. Use only the supplied evidence IDs. If the excerpts cannot "
        "answer the question, return empty claims and insufficient_evidence."
    )


def _request_payload(
    request,
    *,
    generation_model=GENERATION_MODEL,
    selection_schema=None,
    embedding_profile=LIVE_EMBEDDING_PROFILE,
    safety_settings=(),
    structured_context=None,
    thinking_level="MINIMAL",
    output_limit=MAX_OUTPUT_TOKENS,
):
    if isinstance(request, EmbeddingRequest):
        if (
            request.model != embedding_profile.name
            or request.output_dimensionality != embedding_profile.dimension
            or request.task_type not in {"RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"}
            or len(request.texts) != 1
            or not 1 <= len(request.texts[0]) <= 1200
        ):
            raise HostedFailure("limit")
        text = request.texts[0]
        payload = {
            "model": f"models/{request.model}",
            "taskType": request.task_type,
            "outputDimensionality": request.output_dimensionality,
        }
        if request.model == "gemini-embedding-2":
            # Embedding 2 expresses retrieval tasks in the text rather than taskType.
            prefix = (
                "task: search result | query: "
                if request.task_type == "RETRIEVAL_QUERY"
                else "title: none | text: "
            )
            text = prefix + text
            del payload["taskType"]
        payload["content"] = {"parts": [{"text": text}]}
        return "embedContent", payload

    if request.model != generation_model or request.max_output_tokens != output_limit:
        raise HostedFailure("limit")
    data = request.data
    context = (
        structured_context
        if structured_context is not None
        else {
            "question": data.question,
            "firmware": data.firmware,
            "evidence": [
                {"evidence_id": item.evidence_id, "excerpt": item.excerpt} for item in data.evidence
            ],
        }
    )
    return "generateContent", {
        "systemInstruction": {
            "parts": [
                {
                    "text": request.instruction
                    if selection_schema is not None
                    else wire_instruction(request.instruction)
                }
            ]
        },
        "contents": [{"role": "user", "parts": [{"text": json.dumps(context)}]}],
        **({"safetySettings": list(safety_settings)} if safety_settings else {}),
        "generationConfig": {
            "candidateCount": 1,
            "temperature": 0,
            "maxOutputTokens": request.max_output_tokens,
            "thinkingConfig": {"thinkingLevel": thinking_level},
            "responseMimeType": "application/json",
            "responseJsonSchema": _DRAFT_SCHEMA if selection_schema is None else selection_schema,
        },
    }


def _curl_value(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _sandbox_proxy() -> str:
    proxy = getenv("https_proxy") or getenv("HTTPS_PROXY", "")
    try:
        parsed = urlsplit(proxy)
        if re.fullmatch(r"https?://gateway\.docker\.internal(?::[0-9]{1,5})?/?", proxy) and (
            parsed.port is None or parsed.port > 0
        ):
            return proxy
    except ValueError:
        pass
    raise ValueError("Docker sandbox HTTPS proxy is unavailable")


def _curl_request(url, key, payload):
    proxy_args = []
    if key.startswith(SANDBOX_PLACEHOLDER_PREFIX):
        if not url.startswith(f"{_ENDPOINT}/models/"):
            raise HostedFailure("unavailable")
        proxy_args = ["--proxy", _sandbox_proxy(), "--noproxy", ""]
    config = (
        f"url = {_curl_value(url)}\n"
        'header = "Content-Type: application/json"\n'
        f'header = "x-goog-api-key: {key}"\n'
    )
    if payload is not None:
        config += f"data-binary = {_curl_value(payload)}\n"
    return proxy_args, config.encode("ascii")


def _curl_args(proxy_args, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise HostedFailure("timeout")
    return [
        "curl",
        "--disable",
        "--config",
        "-",
        "--proto",
        "=https",
        *proxy_args,
        "--max-time",
        f"{max(0.001, remaining):.3f}",
        "--max-filesize",
        str(_MAX_RESPONSE_BYTES),
        "--silent",
        "--write-out",
        r"\n%{http_code}",
    ]


def _curl_result(process, deadline, config=None):
    with process:
        try:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise HostedFailure("timeout")
            output, _ = process.communicate(config, timeout=remaining)
        finally:
            if process.poll() is None:
                process.kill()
        if process.returncode == 28:
            raise HostedFailure("timeout")
        if process.returncode:
            raise HostedFailure("unavailable")
    body, _, status = output.rpartition(b"\n")
    if len(body) > _MAX_RESPONSE_BYTES or len(status) != 3 or not status.isdigit():
        raise HostedFailure("unavailable")
    return int(status), body


def _request(url, key, payload, deadline):
    proxy_args, config = _curl_request(url, key, payload)
    process = subprocess.Popen(
        _curl_args(proxy_args, deadline),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    result = _curl_result(process, deadline, config)
    if monotonic() >= deadline:
        raise HostedFailure("timeout")
    return result


class PendingGeminiRequest:
    def __init__(self, process, deadline):
        self.process = process
        self.deadline = deadline

    def finish(self):
        # A complete returned body remains available for paid settlement.
        # The calling adapter independently suppresses late output.
        return _curl_result(self.process, self.deadline)

    def cancel(self):
        with self.process:
            if self.process.poll() is None:
                self.process.kill()


def _start_paid_request(url, key, payload, deadline, dispatch):
    proxy_args, config = _curl_request(url, key, payload)
    return _start_bounded_request(proxy_args, config, deadline, dispatch)


def _start_bounded_request(proxy_args, config, deadline, dispatch):
    with TemporaryFile() as source:
        source.write(config)
        source.seek(0)

        def start():
            process = subprocess.Popen(
                _curl_args(proxy_args, deadline),
                stdin=source,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            return PendingGeminiRequest(process, deadline)

        return dispatch(start)


def generation_candidate(body, expected_version, diagnostics):
    diagnostics["check"] = "model_version"
    if body["modelVersion"] != expected_version:
        raise ValueError
    diagnostics["check"] = "candidate_envelope"
    (candidate,) = body["candidates"]
    diagnostics["check"] = "finish_reason"
    finish = candidate["finishReason"]
    if finish != "STOP":
        if finish in ("MAX_TOKENS", "SAFETY", "RECITATION", "OTHER"):
            diagnostics["finish"] = finish
        raise ValueError
    diagnostics["check"] = "content_part"
    (part,) = candidate["content"]["parts"]
    if (
        type(part) is not dict
        or type(part.get("text")) is not str
        or part.keys() - {"text", "thoughtSignature", "thought"}
        or part.get("thought", False) is not False
    ):
        raise ValueError
    diagnostics["signature_present"] = "thoughtSignature" in part
    if diagnostics["signature_present"]:
        diagnostics["check"] = "thought_signature"
        signature = part["thoughtSignature"]
        if type(signature) is not str or not b64decode(signature, validate=True):
            raise ValueError
    return part["text"]


def _generation_response(
    body, expected_version, input_limit, diagnostics, *, campaign=False, selection=None
):
    text = generation_candidate(body, expected_version, diagnostics)
    diagnostics["check"] = "usage"
    usage = body["usageMetadata"]
    prompt = usage["promptTokenCount"]
    output = usage["candidatesTokenCount"]
    thinking = usage.get("thoughtsTokenCount", 0)
    total = usage["totalTokenCount"]
    if (
        any(type(n) is not int for n in (prompt, output, thinking, total))
        or not 1 <= prompt <= input_limit
        or output <= 0
        or thinking < 0
        or output + thinking > MAX_OUTPUT_TOKENS
        or total != prompt + output + thinking
    ):
        raise ValueError
    diagnostics["check"] = "draft_json" if campaign else "draft"
    draft = json.loads(text)
    diagnostics["check"] = "draft"
    if selection is not None:
        draft = selection(draft)
    if type(draft) is not dict or draft.keys() != {"claims", "abstention_reason"}:
        raise ValueError
    draft.update(finish_reason="stop", output_tokens=output + thinking)
    _validate_draft(draft)
    diagnostics["check"] = "passed"
    return draft, prompt, output + thinking


@dataclass(slots=True)
class GeminiHTTP:
    api_key: str = field(repr=False)
    expected_generation_version: str | None
    limits: SmokeLimits
    discover_generation_version: bool = field(default=False, kw_only=True)
    observed_generation_version: str | None = field(default=None, init=False)
    generation_validation: dict = field(default_factory=dict, init=False)
    _usage: SmokeUsage = field(default_factory=SmokeUsage, init=False)
    _elapsed_ms: dict[str, int] = field(default_factory=dict, init=False)
    _lock: Lock = field(default_factory=Lock, init=False, repr=False)
    _stopped: bool = field(default=False, init=False, repr=False)
    failure: str | None = field(default=None, init=False)

    def __post_init__(self):
        if self.api_key.startswith(SANDBOX_PLACEHOLDER_PREFIX):
            suffix = self.api_key.removeprefix(SANDBOX_PLACEHOLDER_PREFIX)
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,121}", suffix):
                raise ValueError("Invalid Docker sandbox credential placeholder")
            _sandbox_proxy()
        elif not re.fullmatch(r"(?:[A-Za-z0-9_-]{20,128}|AQ\.[A-Za-z0-9_-]{20,125})", self.api_key):
            raise ValueError("Invalid Gemini API key format")
        if self.discover_generation_version:
            if self.expected_generation_version is not None:
                raise ValueError("Gemini discovery requires no expected version")
        elif self.expected_generation_version is None or not re.fullmatch(
            r"[A-Za-z0-9_.-]{1,128}", self.expected_generation_version
        ):
            raise ValueError("Invalid expected Gemini model version")

    def usage(self):
        return asdict(self._usage)

    def elapsed_ms(self) -> dict[str, int]:
        return self._elapsed_ms.copy()

    def __call__(self, request, *, timeout_seconds):
        if not self._lock.acquire(blocking=False):
            self._stopped = True
            self.failure = "limit"
            raise HostedFailure("limit")
        completed = False
        try:
            if self._stopped or not 0 < timeout_seconds <= request_timeout_seconds(request):
                raise HostedFailure("limit")
            response = self._dispatch(request, monotonic() + timeout_seconds)
            if self._stopped:
                raise HostedFailure("limit")
            completed = True
            return response
        except HostedFailure as exc:
            self.failure = self.failure or exc.reason
            raise
        except subprocess.TimeoutExpired:
            self.failure = "timeout"
            raise HostedFailure("timeout") from None
        except OSError, ValueError, InvalidGeneration, KeyError, TypeError, RecursionError:
            self.failure = "unavailable"
            raise HostedFailure("unavailable") from None
        finally:
            # Failed or interrupted attempts poison the run and keep their reservations.
            if not completed:
                self._stopped = True
            self._lock.release()

    def _dispatch(self, request, deadline):
        stages = ("RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY", "generation")
        stage = request.task_type if isinstance(request, EmbeddingRequest) else "generation"
        if self._usage.attempts >= len(stages) or stage != stages[self._usage.attempts]:
            raise HostedFailure("limit")
        method, payload = _request_payload(request)
        encoded = json.dumps(payload, separators=(",", ":"))
        if len(encoded) > _MAX_REQUEST_BYTES:
            raise HostedFailure("limit")

        embedding = method == "embedContent"
        if embedding:
            tokens = self.limits.embedding_input
            output = 0
            cost = tokens * self.limits.embedding_rate
        else:
            tokens = self.limits.generation_input
            output = MAX_OUTPUT_TOKENS
            cost = (
                tokens * self.limits.generation_input_rate
                + output * self.limits.generation_output_rate
            )

        self._usage.reserve(tokens, output, cost, self.limits.spend)
        if embedding:
            self._usage.embedding_input_reserved += tokens
        started = monotonic()
        try:
            status, raw = _request(
                f"{_ENDPOINT}/models/{request.model}:{method}", self.api_key, encoded, deadline
            )
        finally:
            self._elapsed_ms[stage] = round((monotonic() - started) * 1000)
        if status == 429:
            raise HostedFailure("quota")
        if status != 200:
            raise HostedFailure("unavailable")
        body = json.loads(raw)
        if embedding:
            vector = body["embedding"]["values"]
            if type(vector) is not list:
                raise EmbeddingError("Invalid hosted embedding response")
            normalize(vector, LIVE_EMBEDDING_PROFILE.dimension)
            draft = [vector]
        else:
            self.generation_validation["check"] = "model_version"
            version = body["modelVersion"]
            expected_version = self.expected_generation_version
            if self.discover_generation_version:
                if type(version) is not str or not re.fullmatch(
                    re.escape(GENERATION_MODEL) + r"(?:-[0-9]{1,12}(?:[.-][0-9]{1,12}){0,3})?",
                    version,
                ):
                    raise ValueError("Unexpected Gemini discovery version")
                expected_version = version
            if version == expected_version:
                self.observed_generation_version = version
            draft, reported_input, reported_output = _generation_response(
                body, expected_version, tokens, self.generation_validation
            )
            self._usage.generation_input_reported += reported_input
            self._usage.generation_output_reported += reported_output
        if monotonic() >= deadline:
            raise HostedFailure("timeout")
        return TransportResponse(200, draft)
