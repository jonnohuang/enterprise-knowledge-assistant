"""Credential-free Anthropic request and response contract."""

import json
from collections.abc import Callable
from time import monotonic

MODEL = "claude-haiku-5-5"
HOST = "api.anthropic.com"
PATH = "/v1/messages"
API_VERSION = "2026-10-21"
MAX_REQUEST_BYTES = 16_384
MAX_RESPONSE_BYTES = 32_768
MAX_OUTPUT_TOKENS = 800
SYNTHETIC_OUTPUT_TOKENS = 64
SYNTHETIC_INPUT_LIMIT = 1024
SYNTHETIC_SCHEMA = {
    "type": "object",
    "properties": {"color": {"type": "string", "enum": ["blue"]}},
    "required": ["color"],
    "additionalProperties": False,
}


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON property")
    return result


def _nonfinite(_):
    raise ValueError("Non-finite JSON number")


def json_object(raw):
    try:
        value = json.loads(raw, object_pairs_hook=_unique, parse_constant=_nonfinite)
    except ValueError, RecursionError:
        raise ValueError("Invalid structured JSON") from None
    if type(value) is not dict:
        raise ValueError("Expected structured JSON object")
    return value


def _wire_schema(schema):
    # The provider grammar does not enforce these Pydantic constraints. The
    # application still validates the original schema on receipt.
    result = {k: schema[k] for k in ("type", "enum", "const", "$ref", "required") if k in schema}
    for key in ("$defs", "properties"):
        if key in schema:
            result[key] = {name: _wire_schema(value) for name, value in schema[key].items()}
    if "items" in schema:
        result["items"] = _wire_schema(schema["items"])
    if "anyOf" in schema:
        result["anyOf"] = [_wire_schema(value) for value in schema["anyOf"]]
    if schema.get("type") == "object":
        result["additionalProperties"] = False
    return result


def message_request(instruction, payload, schema, max_tokens):
    if type(max_tokens) is not int or not 1 <= max_tokens <= MAX_OUTPUT_TOKENS:
        raise ValueError("Invalid Anthropic output limit")
    body = json.dumps(
        {
            "model": MODEL,
            "max_tokens": max_tokens,
            "system": instruction,
            "messages": [{"role": "user", "content": json.dumps(payload, allow_nan=False)}],
            "output_config": {"format": {"type": "json_schema", "schema": _wire_schema(schema)}},
        },
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")
    if len(body) > MAX_REQUEST_BYTES:
        raise ValueError("Anthropic request exceeds the byte limit")
    return body


def live_request(body):
    request = json_object(body)
    request.update(
        service_tier="standard_only", inference_geo="global", thinking={"type": "disabled"}
    )
    body = json.dumps(request, separators=(",", ":"), sort_keys=True).encode("ascii")
    if len(body) > MAX_REQUEST_BYTES:
        raise ValueError("Anthropic request exceeds the byte limit")
    return body


def synthetic_request():
    return live_request(
        message_request(
            "Return the color of the fictional cube using the provided JSON schema.",
            {"fictional_cube_color": "blue"},
            SYNTHETIC_SCHEMA,
            SYNTHETIC_OUTPUT_TOKENS,
        )
    )


def response_usage(envelope):
    if envelope.get("type") != "message" or envelope.get("model") != MODEL:
        raise ValueError("Unexpected Anthropic response identity")
    usage = envelope.get("usage")
    if type(usage) is not dict:
        raise ValueError("Missing Anthropic usage")
    if (
        usage.get("service_tier") not in (None, "standard")
        or usage.get("speed") not in (None, "standard")
        or usage.get("inference_geo") not in (None, "global")
    ):
        raise ValueError("Unexpected Anthropic billing dimension")
    server_tools = usage.get("server_tool_use")
    if server_tools is not None and (
        type(server_tools) is not dict
        or any(type(value) is not int or value != 0 for value in server_tools.values())
    ):
        raise ValueError("Unexpected Anthropic server tool usage")
    counts = tuple(usage.get(key) for key in ("input_tokens", "output_tokens"))
    for key in ("cache_creation_input_tokens", "cache_read_input_tokens"):
        tokens = usage.get(key, 0)
        if type(tokens) is not int or tokens != 0:
            raise ValueError("Unexpected Anthropic cache usage")
    if any(type(value) is not int or not 0 <= value <= 10_000_000 for value in counts):
        raise ValueError("Invalid Anthropic usage")
    return counts


def response_object(envelope):
    if envelope.get("stop_reason") != "end_turn" or envelope.get("stop_sequence") is not None:
        raise ValueError("Anthropic did not finish a structured response")
    blocks = envelope.get("content")
    if type(blocks) is not list or len(blocks) != 1:
        raise ValueError("Expected a single Anthropic text block")
    block = blocks[0]
    if type(block) is not dict or block.get("type") != "text" or type(block.get("text")) is not str:
        raise ValueError("Expected an Anthropic text block")
    return json_object(block["text"])


class AnthropicGenerator:
    """Structured generator for a future explicitly authorized host transport."""

    name = MODEL

    def __init__(self, transport: Callable[[bytes, float], bytes]):
        self._transport = transport

    def generate(self, instruction, payload, schema, *, max_tokens: int, deadline: float) -> dict:
        if deadline <= monotonic():
            raise TimeoutError("Anthropic generation deadline exceeded")
        from .query import InvalidGeneration

        try:
            body = message_request(instruction, payload, schema, max_tokens)
            raw = self._transport(live_request(body), deadline)
            if deadline <= monotonic():
                raise TimeoutError("Anthropic generation deadline exceeded")
            if type(raw) is not bytes or len(raw) > MAX_RESPONSE_BYTES:
                raise ValueError("Anthropic response exceeds the byte limit")
            envelope = json_object(raw)
            if response_usage(envelope)[1] > max_tokens:
                raise ValueError("Anthropic output usage exceeds the request limit")
            return response_object(envelope)
        except ValueError:
            raise InvalidGeneration("Invalid Anthropic generation") from None
