"""Conservative token estimates for the OpenRouter-compatible chat request."""

from __future__ import annotations

import json
import math

import tiktoken

from app.services.model_client import _outbound

# tiktoken has no GPT-6 entries, so OpenAI models use o200k_base, the newest
# OpenAI encoding (GPT-4o, GPT-5, and the o-series). Other providers' tokenizers
# are not available here; they can split the same text into more tokens, so their
# count is raised. Both are estimates; the safety margin absorbs small differences.
_ENCODING = "o200k_base"
_OTHER_PROVIDER_FACTOR = 1.3

_CHAT_MESSAGE_OVERHEAD = 4
_CHAT_REPLY_OVERHEAD = 3
_SCHEMA_OVERHEAD = 32
_SAFETY_MARGIN = 64


class ContextWindowExceeded(ValueError):
    """A model request exceeds the configured dialogue budget."""


def _is_openai(model_id: str) -> bool:
    return model_id.startswith("openai/") or "/" not in model_id


def estimate_request_tokens(
    *,
    model_id: str,
    instructions: str,
    material: str,
    schema: dict,
) -> int:
    """Estimate system, user, schema, and message-framing input tokens."""
    encoding = tiktoken.get_encoding(_ENCODING)

    def count(text: str) -> int:
        return len(encoding.encode(text, disallowed_special=()))

    system, user = _outbound(instructions, material)
    serialized_schema = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
    text = count(system) + count(user) + count(serialized_schema)
    if not _is_openai(model_id):
        text = math.ceil(text * _OTHER_PROVIDER_FACTOR)
    return (
        text
        + 2 * _CHAT_MESSAGE_OVERHEAD
        + _CHAT_REPLY_OVERHEAD
        + _SCHEMA_OVERHEAD
        + _SAFETY_MARGIN
    )


def estimate_total_request_tokens(
    *,
    model_id: str,
    instructions: str,
    material: str,
    schema: dict,
    output_tokens: int,
) -> int:
    """Include the reserved completion size in the configured context budget."""
    return (
        estimate_request_tokens(
            model_id=model_id,
            instructions=instructions,
            material=material,
            schema=schema,
        )
        + output_tokens
    )
