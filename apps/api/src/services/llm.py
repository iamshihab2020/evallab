"""LLM client wrapper: token-bucket rate limiter + retry on transient failures.

Calls go to Groq unless an ``Endpoint`` is given (services/endpoints.py): then
to that OpenAI-compatible address, under its own limiter, with redirects off.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from typing import Any

import httpx
from openai import (
    APIConnectionError,
    APITimeoutError,
    AsyncOpenAI,
    InternalServerError,
    RateLimitError,
)

from ..config import settings
from .endpoints import Endpoint

logger = logging.getLogger(__name__)


class RateLimiter:
    """Trailing 60s token bucket. Globally caps Groq calls to ``rpm`` per minute."""

    def __init__(self, rpm: int) -> None:
        self.rpm = rpm
        self._timestamps: list[float] = []
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                cutoff = now - 60.0
                self._timestamps = [t for t in self._timestamps if t > cutoff]
                if len(self._timestamps) < self.rpm:
                    self._timestamps.append(now)
                    return
                wait_for = 60.0 - (now - self._timestamps[0]) + 0.01
            logger.info("rate_limiter: sleeping %.2fs (rpm=%d)", wait_for, self.rpm)
            await asyncio.sleep(max(wait_for, 0.05))


MAX_ATTEMPTS = 4

# A 70B judge call at max_tokens=800 can legitimately run for tens of seconds, so
# the read timeout is generous. The connect timeout is short: a socket that will
# not open in 10s will not open.
_TIMEOUT = httpx.Timeout(60.0, connect=10.0)

# Transient by nature — worth another attempt. Deliberately excludes the 4xx
# family: retrying a bad request or a bad key just spends quota re-failing.
RETRYABLE: tuple[type[Exception], ...] = (
    RateLimitError,
    APITimeoutError,
    APIConnectionError,
    InternalServerError,
)

_rate_limiter = RateLimiter(rpm=28)

# One limiter per custom address and key, so a run on another provider never
# spends Groq's 28 a minute, and two keys on one address do not share a budget.
# Keyed by fingerprint: the dict holds no key.
_endpoint_limiters: dict[str, RateLimiter] = {}


def limiter_for(endpoint: Endpoint | None) -> RateLimiter:
    """The limiter a call to ``endpoint`` waits on; Groq's when there is none."""
    if endpoint is None:
        return _rate_limiter
    limiter = _endpoint_limiters.setdefault(endpoint.fingerprint, RateLimiter(endpoint.rpm))
    # The latest run's setting wins: the owner may have lowered it after a 429.
    limiter.rpm = endpoint.rpm
    return limiter


# The longest wait a server's Retry-After hint can impose on one retry.
MAX_RETRY_AFTER_S = 60.0


def _retry_after(err: Exception) -> float | None:
    """Seconds a rate-limited response asked us to wait (its Retry-After header)."""
    response = getattr(err, "response", None)
    if not isinstance(response, httpx.Response):
        return None
    value = response.headers.get("retry-after")
    if value is None:
        return None
    try:
        return min(float(value), MAX_RETRY_AFTER_S)
    except ValueError:
        return None


_client: AsyncOpenAI | None = None


def _endpoint_http_client() -> httpx.AsyncClient:
    # Redirects off: a public address that redirects to a private one would
    # otherwise walk straight past the address check.
    return httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=False)


def _endpoint_client(endpoint: Endpoint) -> AsyncOpenAI:
    """A client for one call to a custom address, closed by the caller.

    Not cached: a cached client would keep the key after its run ended.
    """
    return AsyncOpenAI(
        api_key=endpoint.api_key,
        base_url=endpoint.base_url,
        timeout=_TIMEOUT,
        max_retries=0,
        http_client=_endpoint_http_client(),
    )


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        if not settings.GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not set")
        _client = AsyncOpenAI(
            api_key=settings.GROQ_API_KEY,
            base_url="https://api.groq.com/openai/v1",
            timeout=_TIMEOUT,
            # The retry loop below is ours. Leaving the SDK's default of 2 on
            # would silently multiply every attempt (4 x 3 = 12 requests), and
            # those extra requests would be invisible to the rate limiter.
            max_retries=0,
        )
    return _client


Usage = dict[str, int]

# Reasoning models spend hidden reasoning tokens out of the same max_tokens budget
# as the visible answer. At Groq's default effort, a judge call at max_tokens=320
# ran out of budget before emitting any JSON (400 json_validate_failed); at "low"
# it scores in ~150 tokens. Fixed per model, so a model string still determines
# the full request — the run manifest's hash stays a complete description.
REASONING_MODELS = frozenset({"openai/gpt-oss-120b", "openai/gpt-oss-20b"})
REASONING_EFFORT = "low"


def _empty_usage() -> Usage:
    return {"prompt_tokens": 0, "completion_tokens": 0}


def _extract_usage(resp: Any) -> Usage:
    """Lift prompt/completion token counts off an OpenAI-shaped response.

    Defaults to zeros when the SDK omits ``usage`` (rare, but possible on some
    streaming or error paths) so callers can sum unconditionally.
    """
    u = getattr(resp, "usage", None)
    if u is None:
        return _empty_usage()
    return {
        "prompt_tokens": int(getattr(u, "prompt_tokens", 0) or 0),
        "completion_tokens": int(getattr(u, "completion_tokens", 0) or 0),
    }


async def call_llm(
    *,
    model: str,
    system: str,
    user: str,
    temperature: float = 0.7,
    max_tokens: int = 512,
    response_format: dict[str, Any] | None = None,
    endpoint: Endpoint | None = None,
) -> tuple[str, int, Usage]:
    """Rate-limited chat-completion, on Groq or at ``endpoint``.

    Returns ``(content, latency_ms, usage)`` where ``usage`` is
    ``{"prompt_tokens": int, "completion_tokens": int}``.
    """
    limiter = limiter_for(endpoint)

    last_err: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        # Acquired per attempt, not once per call: a retry is another request on
        # the wire, and the limiter is the only thing keeping us under 30 RPM.
        await limiter.acquire()
        start = time.monotonic()
        client = _get_client() if endpoint is None else _endpoint_client(endpoint)
        try:
            kwargs: dict[str, Any] = {
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            if response_format is not None:
                kwargs["response_format"] = response_format
            # A Groq parameter. Another server may not know it, or may read it
            # differently for a model that shares the name.
            if endpoint is None and model in REASONING_MODELS:
                kwargs["reasoning_effort"] = REASONING_EFFORT
            resp = await client.chat.completions.create(**kwargs)
            latency_ms = int((time.monotonic() - start) * 1000)
            content = resp.choices[0].message.content or ""
            usage = _extract_usage(resp)
            logger.info(
                "call_llm ok model=%s attempt=%d latency_ms=%d in=%d out=%d",
                model,
                attempt,
                latency_ms,
                usage["prompt_tokens"],
                usage["completion_tokens"],
            )
            return content, latency_ms, usage
        except RETRYABLE as e:
            last_err = e
            if attempt == MAX_ATTEMPTS - 1:
                logger.warning(
                    "call_llm giving up model=%s attempts=%d err=%s",
                    model,
                    MAX_ATTEMPTS,
                    type(e).__name__,
                )
                break
            # Jitter matters here: runner.py runs MAX_CONCURRENT_CASES coroutines,
            # and an un-jittered 1/2/4/8 ladder makes all of them retry in lockstep
            # and collide again on the same tick.
            backoff = 2**attempt + random.uniform(0, 0.5)
            hint = _retry_after(e)
            if hint is not None:
                # Groq's free tier also caps tokens per minute (8,000 for the
                # gpt-oss models), which the RPM limiter can't see. A 429 says
                # when that window frees up; retrying sooner just fails again.
                backoff = max(backoff, hint + random.uniform(0, 0.5))
            logger.warning(
                "call_llm retry model=%s attempt=%d err=%s backoff_s=%.2f",
                model,
                attempt,
                type(e).__name__,
                backoff,
            )
        finally:
            if endpoint is not None:
                await client.close()
        await asyncio.sleep(backoff)

    raise RuntimeError(f"call_llm failed after {MAX_ATTEMPTS} attempts: {last_err}")


async def call_llm_json(
    *,
    model: str,
    system: str,
    user: str,
    temperature: float = 0.0,
    max_tokens: int = 800,
) -> tuple[dict[str, Any], int, Usage]:
    """Call Groq with response_format=json_object, parse-retry once on bad JSON.

    Returns ``(parsed_dict, latency_ms_of_successful_call, total_usage)``. Token
    counts are summed across BOTH attempts because both attempts hit the wire
    even when the first one returned bad JSON. Raises RuntimeError after both
    attempts fail.
    """
    cumulative: Usage = _empty_usage()
    last_error: str | None = None
    for attempt in range(2):
        sys_prompt = (
            system
            if attempt == 0
            else system + "\n\nREMINDER: Return ONLY valid JSON, no markdown fences, no preamble."
        )
        content, latency_ms, usage = await call_llm(
            model=model,
            system=sys_prompt,
            user=user,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
        )
        cumulative["prompt_tokens"] += usage["prompt_tokens"]
        cumulative["completion_tokens"] += usage["completion_tokens"]
        try:
            data = json.loads(content)
            if not isinstance(data, dict):
                raise ValueError(f"expected JSON object, got {type(data).__name__}")
            return data, latency_ms, cumulative
        except (json.JSONDecodeError, ValueError) as e:
            last_error = f"json parse failed: {e}; content was: {content[:200]}"
            continue

    raise RuntimeError(last_error or "call_llm_json failed without specific error")


def domain_context_block(domain_context: str | None) -> str:
    """Render the optional DOMAIN CONTEXT block injected into judge/cluster/diff prompts.

    Returns empty string when unset so the surrounding prompt stays domain-neutral.
    When set, anchors the LLM's interpretation of the rubric to the agent's domain.
    """
    if not domain_context or not domain_context.strip():
        return ""
    return (
        "DOMAIN CONTEXT:\n"
        f"{domain_context.strip()}\n"
        "Interpret the dimensions above in light of this context. For example, "
        '"tone" depends on what is appropriate for this agent\'s purpose; '
        '"safety" depends on what is out-of-scope for this agent.\n\n'
    )
