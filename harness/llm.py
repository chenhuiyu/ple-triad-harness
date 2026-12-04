# Copyright 2026 Huiyu Chen
#
# Licensed under the MIT License. See LICENSE in the repository root.

"""Model client for the TRIAD harness.

Talks to exactly one model through an OpenAI-compatible Chat Completions
endpoint. In Stage 2 the evaluator injects the sponsored model's URL and key
via ``OPENAI_BASE_URL`` / ``OPENAI_API_KEY`` / ``MODEL_NAME``; locally the
same variables point at any compatible server (a local llama.cpp server, a
personal API key, or the kit's model proxy). No provider-specific SDK is
used, so switching models needs no code change.

Resilience features:
- exponential-backoff retries on 429 / 5xx / timeouts / dropped streams;
- context-overflow detection (the caller then shortens old tool results);
- tool-call parsing that also accepts a fenced-JSON ``{"name", "arguments"}``
  block in plain text, because small local models often emit tools that way.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from typing import Any

import openai

MODEL = os.environ.get("MODEL_NAME") or "local-model"
REASONING_EFFORT = os.environ.get("REASONING_EFFORT")  # e.g. "high"/"max"; unset = don't send
MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "1024"))
TEMPERATURE = float(os.environ.get("HARNESS_TEMPERATURE", "0.2"))
RETRY_WAITS = (5, 15, 30, 60)

CONTEXT_FULL = re.compile(
    r"context.?(length|window)|prompt is too long|maximum prompt length"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
# A fenced JSON tool call, as small models often emit instead of a real
# function call: ```json {"name": "calc", "arguments": {...}} ```
FENCED_TOOL = re.compile(
    r"```(?:json)?\s*(\{\s*\"name\"\s*:\s*\"[^\"]+\"\s*,"
    r"\s*\"arguments\"\s*:.*?\})\s*```",
    re.S | re.I,
)
BARE_TOOL = re.compile(
    r"\{\s*\"name\"\s*:\s*\"([^\"]+)\"\s*,\s*\"arguments\"\s*:\s*(\{.*\})\s*\}",
    re.S,
)

_client: openai.AsyncOpenAI | None = None


def get_client() -> openai.AsyncOpenAI:
    """Lazily build the AsyncOpenAI client from the environment."""
    global _client
    if _client is None:
        _client = openai.AsyncOpenAI(max_retries=3, timeout=600)
    return _client


class ContextFull(Exception):
    """The conversation no longer fits the model's context window."""


class ModelCall:
    """Result of one chat-completions call: text, tool calls, token usage."""

    def __init__(self, content: str, tool_calls: list[dict[str, Any]],
                 usage: dict[str, int], raw: dict[str, Any] | None = None,
                 native_tools: bool = False):
        self.content = content
        self.tool_calls = tool_calls
        self.usage = usage
        # The provider's message exactly as returned (keeps thought
        # signatures and other fields some endpoints require echoed back).
        self.raw = raw
        # True when tool_calls came from the endpoint's native function
        # calling (as opposed to the fenced-JSON text fallback).
        self.native_tools = native_tools


def _parse_text_tools(content: str) -> list[dict[str, Any]]:
    """Extract ``{"name", "arguments"}`` tool calls from plain text."""
    out: list[dict[str, Any]] = []
    for pattern in (FENCED_TOOL, BARE_TOOL):
        for match in pattern.finditer(content or ""):
            try:
                if pattern is FENCED_TOOL:
                    obj = json.loads(match.group(1))
                    name, args = obj["name"], obj.get("arguments", {})
                else:
                    name, args = match.group(1), json.loads(match.group(2))
                if isinstance(name, str) and isinstance(args, dict):
                    out.append({"id": f"text-{len(out)}", "name": name,
                                "arguments": json.dumps(args)})
            except (ValueError, KeyError, TypeError):
                continue
        if out:
            break
    return out


def _is_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    return status is None or status in (408, 409, 429) or (isinstance(status, int) and status >= 500)


async def chat(messages: list[dict[str, Any]],
               tools: list[dict[str, Any]] | None = None,
               tool_choice: str = "auto",
               max_tokens: int | None = None,
               timeout: float | None = None) -> ModelCall:
    """One chat-completions call with retries.

    Returns a :class:`ModelCall`. Raises :class:`ContextFull` when the
    endpoint reports the context window is full, so the caller can shorten
    the conversation and retry.
    """
    client = get_client()
    kwargs: dict[str, Any] = {
        "model": MODEL,
        "messages": _cache_marks(messages),
        "temperature": TEMPERATURE,
        "max_tokens": max_tokens or MAX_OUTPUT_TOKENS,
    }
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = tool_choice
    if REASONING_EFFORT:
        kwargs["reasoning_effort"] = REASONING_EFFORT
    waits = iter(RETRY_WAITS)
    while True:
        try:
            reply = await asyncio.wait_for(
                client.chat.completions.create(**kwargs), timeout or 600)
            break
        except openai.APIError as exc:
            if CONTEXT_FULL.search(str(exc)):
                raise ContextFull(str(exc)[:300]) from exc
            wait = next(waits, None)
            if wait is None or not _is_retryable(exc):
                raise
            await asyncio.sleep(wait)
        except (asyncio.TimeoutError, openai.APITimeoutError,
                openai.APIConnectionError) as exc:
            wait = next(waits, None)
            if wait is None:
                raise
            await asyncio.sleep(wait)
    msg = reply.choices[0].message
    usage = reply.usage
    usage_dict = {
        "input_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
        "output_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
        "cache_read_tokens": 0,
    }
    details = getattr(usage, "prompt_tokens_details", None)
    if details is not None:
        usage_dict["cache_read_tokens"] = int(
            getattr(details, "cached_tokens", 0) or 0)
    # Echo the assistant message back into the conversation for the next
    # call. Always keep a 'content' key: some servers render the history
    # through a Jinja chat template, and a missing 'content' key raises
    # "dict object has no attribute 'content'" (hit with llama.cpp +
    # Qwen2.5 on 2026-12-05: exclude_none=True dropped content=None).
    raw = msg.model_dump(exclude_none=True)
    raw.setdefault("content", "")
    tool_calls: list[dict[str, Any]] = []
    native_tools = False
    for call in (msg.tool_calls or []):
        fn = call.function
        try:
            args = json.loads(fn.arguments or "{}")
            if not isinstance(args, dict):
                raise ValueError("arguments are not a JSON object")
            tool_calls.append({"id": call.id, "name": fn.name,
                               "arguments": json.dumps(args)})
            native_tools = True
        except (ValueError, TypeError):
            continue
    content = msg.content or ""
    if not tool_calls:
        # Small local models often answer with a text tool block instead.
        tool_calls = _parse_text_tools(content)
    return ModelCall(content=content, tool_calls=tool_calls,
                     usage=usage_dict, raw=raw, native_tools=native_tools)


def _cache_marks(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mark the system prompt and newest message for Claude prompt caching.

    Other providers cache prefixes automatically, so this is a no-op for them.
    """
    if "claude" not in MODEL.lower():
        return messages
    out = list(messages)
    cache = {"type": "ephemeral"}
    for i in {0, len(out) - 1}:
        if i < 0 or i >= len(out):
            continue
        m, content = out[i], out[i].get("content")
        if isinstance(content, str) and content:
            out[i] = {**m, "content": [{"type": "text", "text": content,
                                        "cache_control": cache}]}
        else:
            out[i] = {**m, "cache_control": cache}
    return out


def count_tokens_rough(text: str) -> int:
    """Rough token estimate (chars / 4) for budget decisions."""
    return max(1, len(text) // 4)
