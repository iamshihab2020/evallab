"""Retry behaviour of call_llm: what gets retried, how long it waits, when it stops.

The client is faked rather than mocked at the HTTP layer — the behaviour under
test is the retry loop in ``src/services/llm.py``, not the OpenAI SDK.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from openai import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    InternalServerError,
    RateLimitError,
)

from src.services import llm as llm_mod

_REQUEST = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def _response(status: int, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status_code=status, request=_REQUEST, headers=headers)


def _rate_limit() -> Exception:
    return RateLimitError("429 rate limit", response=_response(429), body=None)


def _server_error() -> Exception:
    return InternalServerError("500 upstream", response=_response(500), body=None)


def _timeout() -> Exception:
    return APITimeoutError(request=_REQUEST)


def _connection() -> Exception:
    return APIConnectionError(request=_REQUEST)


def _auth() -> Exception:
    return AuthenticationError("401 bad key", response=_response(401), body=None)


TRANSIENT: list[Callable[[], Exception]] = [_rate_limit, _server_error, _timeout, _connection]


class _FakeCompletions:
    """Raises the queued errors in order, then returns a well-formed response."""

    def __init__(self, errors: list[Exception]) -> None:
        self._errors = list(errors)
        self.calls = 0

    async def create(self, **kwargs: Any) -> Any:
        self.calls += 1
        if self._errors:
            raise self._errors.pop(0)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
            usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7),
        )


def _fake_client(errors: list[Exception]) -> Any:
    completions = _FakeCompletions(errors)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions))


class _CountingLimiter(llm_mod.RateLimiter):
    """Never blocks; records how many slots the call actually took."""

    def __init__(self) -> None:
        super().__init__(rpm=10_000)
        self.acquires = 0

    async def acquire(self) -> None:
        self.acquires += 1
        await super().acquire()


@pytest.fixture(autouse=True)
def _isolated_limiter() -> Iterator[_CountingLimiter]:
    """Keep the module-level bucket out of the tests (and the tests out of it)."""
    limiter = _CountingLimiter()
    with patch.object(llm_mod, "_rate_limiter", limiter):
        yield limiter


async def _call(client: Any, sleeps: list[float]) -> tuple[str, int, llm_mod.Usage]:
    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    with (
        patch.object(llm_mod, "_get_client", lambda: client),
        patch("src.services.llm.asyncio.sleep", fake_sleep),
    ):
        return await llm_mod.call_llm(model="m", system="s", user="u")


@pytest.mark.asyncio
@pytest.mark.parametrize("make_error", TRANSIENT, ids=[f.__name__ for f in TRANSIENT])
async def test_transient_error_is_retried_then_succeeds(
    make_error: Callable[[], Exception],
) -> None:
    client = _fake_client([make_error()])
    sleeps: list[float] = []

    content, _latency, usage = await _call(client, sleeps)

    assert content == "ok"
    assert usage == {"prompt_tokens": 11, "completion_tokens": 7}
    assert client.chat.completions.calls == 2, "should have retried exactly once"
    assert len(sleeps) == 1


@pytest.mark.asyncio
async def test_non_retryable_error_propagates_without_retrying() -> None:
    """A bad key is not transient. Retrying it just spends quota re-failing."""
    client = _fake_client([_auth() for _ in range(4)])
    sleeps: list[float] = []

    with pytest.raises(AuthenticationError):
        await _call(client, sleeps)

    assert client.chat.completions.calls == 1
    assert sleeps == []


@pytest.mark.asyncio
async def test_gives_up_after_max_attempts() -> None:
    client = _fake_client([_server_error() for _ in range(llm_mod.MAX_ATTEMPTS)])
    sleeps: list[float] = []

    with pytest.raises(RuntimeError, match="failed after 4 attempts"):
        await _call(client, sleeps)

    assert client.chat.completions.calls == llm_mod.MAX_ATTEMPTS
    # Backoff happens between attempts, so one fewer sleep than attempts.
    assert len(sleeps) == llm_mod.MAX_ATTEMPTS - 1


@pytest.mark.asyncio
async def test_backoff_ladder_is_jittered_within_bounds() -> None:
    """1/2/4s base, plus up to 0.5s of jitter so concurrent cases desynchronise."""
    client = _fake_client([_rate_limit() for _ in range(llm_mod.MAX_ATTEMPTS)])
    sleeps: list[float] = []

    with pytest.raises(RuntimeError):
        await _call(client, sleeps)

    for attempt, waited in enumerate(sleeps):
        base = float(2**attempt)
        assert base <= waited < base + 0.5, f"attempt {attempt}: {waited} outside jitter band"

    # The bases already differ, so uniqueness proves nothing. What matters is that
    # the waits are not the bare ladder — that is the part that desynchronises.
    assert any(waited != float(2**i) for i, waited in enumerate(sleeps)), "no jitter applied"


@pytest.mark.asyncio
async def test_rate_limiter_is_acquired_once_per_wire_call(
    _isolated_limiter: _CountingLimiter,
) -> None:
    """A retry is another request. If it skips the bucket, 28 RPM is a fiction."""
    client = _fake_client([_server_error(), _timeout()])
    sleeps: list[float] = []

    await _call(client, sleeps)

    assert client.chat.completions.calls == 3
    assert _isolated_limiter.acquires == 3


def _rate_limit_after(seconds: str) -> Exception:
    response = _response(429, {"retry-after": seconds})
    return RateLimitError("429 tokens per minute", response=response, body=None)


@pytest.mark.asyncio
async def test_waits_as_long_as_retry_after_asks() -> None:
    """A tokens-per-minute 429 says when the window frees up; the ladder alone is too short."""
    client = _fake_client([_rate_limit_after("6.5")])
    sleeps: list[float] = []

    await _call(client, sleeps)

    assert len(sleeps) == 1
    assert 6.5 <= sleeps[0] < 7.0


@pytest.mark.asyncio
async def test_retry_after_is_capped_and_ignored_when_malformed() -> None:
    client = _fake_client([_rate_limit_after("600"), _rate_limit_after("soon")])
    sleeps: list[float] = []

    await _call(client, sleeps)

    assert llm_mod.MAX_RETRY_AFTER_S <= sleeps[0] < llm_mod.MAX_RETRY_AFTER_S + 0.5
    # Unparseable hint: fall back to the plain ladder (2s base on the second retry).
    assert 2.0 <= sleeps[1] < 2.5
