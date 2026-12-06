"""call_llm at a custom endpoint: its own limiter, no redirects, no key in logs.

The HTTP layer is real (the OpenAI SDK over httpx); only the transport is
replaced, so these see the request exactly as it would leave the server.
"""

from __future__ import annotations

import json
import logging
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.services import llm as llm_mod
from src.services.endpoints import Endpoint

KEY = "sk-endpoint-test-key-0123456789"
ENDPOINT = Endpoint(base_url="https://models.example.com/v1", api_key=KEY, rpm=60)


def _completion(content: str = "hello") -> dict[str, Any]:
    return {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9},
    }


class _Server:
    """Records each request and answers from a handler."""

    def __init__(self, handler: Any = None) -> None:
        self.requests: list[httpx.Request] = []
        self._handler = handler or (lambda _r: httpx.Response(200, json=_completion()))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response: httpx.Response = self._handler(request)
        return response

    def client(self) -> httpx.AsyncClient:
        # The same settings as llm._endpoint_http_client, over this transport.
        return httpx.AsyncClient(
            transport=httpx.MockTransport(self), follow_redirects=False, timeout=5.0
        )


@pytest.fixture(autouse=True)
def _fresh_limiters() -> Any:
    saved = dict(llm_mod._endpoint_limiters)
    llm_mod._endpoint_limiters.clear()
    yield
    llm_mod._endpoint_limiters.clear()
    llm_mod._endpoint_limiters.update(saved)


def test_a_custom_endpoint_has_its_own_limiter() -> None:
    assert llm_mod.limiter_for(None) is llm_mod._rate_limiter
    mine = llm_mod.limiter_for(ENDPOINT)
    assert mine is not llm_mod._rate_limiter
    assert mine.rpm == 60
    # The same address and key share a budget; another key does not.
    assert llm_mod.limiter_for(Endpoint(ENDPOINT.base_url, KEY, rpm=60)) is mine
    other = llm_mod.limiter_for(Endpoint(ENDPOINT.base_url, "sk-another-key-9876543210"))
    assert other is not mine
    # The latest setting for an address and key wins.
    assert llm_mod.limiter_for(Endpoint(ENDPOINT.base_url, KEY, rpm=5)).rpm == 5


async def test_a_call_goes_to_the_endpoint_with_its_key_and_spends_no_groq_budget() -> None:
    server = _Server()
    groq_acquire = AsyncMock(side_effect=AssertionError("Groq's limiter must not be used"))
    with (
        patch.object(llm_mod, "_endpoint_http_client", server.client),
        patch.object(llm_mod._rate_limiter, "acquire", groq_acquire),
        patch.object(llm_mod, "_get_client", side_effect=AssertionError("not Groq")),
    ):
        content, _latency, usage = await llm_mod.call_llm(
            model="openai/gpt-oss-120b", system="s", user="u", endpoint=ENDPOINT
        )

    assert content == "hello"
    assert usage == {"prompt_tokens": 7, "completion_tokens": 2}
    [request] = server.requests
    assert str(request.url) == "https://models.example.com/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    # reasoning_effort is Groq's, even for a model name Groq would send it for.
    assert "reasoning_effort" not in json.loads(request.content)


async def test_a_redirect_is_not_followed() -> None:
    server = _Server(
        lambda r: httpx.Response(307, headers={"location": "http://169.254.169.254/latest"})
    )
    with patch.object(llm_mod, "_endpoint_http_client", server.client):
        with pytest.raises(Exception):  # noqa: B017 - the SDK's status error, whichever it is
            await llm_mod.call_llm(model="m", system="s", user="u", endpoint=ENDPOINT)
    assert [str(r.url) for r in server.requests] == [
        "https://models.example.com/v1/chat/completions"
    ]


async def test_the_key_is_not_logged_even_at_debug(caplog: pytest.LogCaptureFixture) -> None:
    calls = 0

    def flaky(_r: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, json={"error": "busy"})
        return httpx.Response(200, json=_completion())

    server = _Server(flaky)
    caplog.set_level(logging.DEBUG)
    with (
        patch.object(llm_mod, "_endpoint_http_client", server.client),
        patch.object(llm_mod.asyncio, "sleep", AsyncMock()),
    ):
        await llm_mod.call_llm(model="m", system="s", user="u", endpoint=ENDPOINT)

    assert calls == 2
    assert caplog.records, "the call should have logged something"
    assert KEY not in caplog.text


async def test_groq_calls_still_use_groq() -> None:
    # Existing behaviour: no endpoint means the cached Groq client and limiter.
    sent: dict[str, Any] = {}

    async def create(**kwargs: Any) -> Any:
        sent.update(kwargs)
        return type(
            "R",
            (),
            {
                "choices": [type("C", (), {"message": type("M", (), {"content": "ok"})()})()],
                "usage": None,
            },
        )()

    client = type("Cl", (), {"chat": type("Ch", (), {"completions": type("Co", (), {})()})()})()
    client.chat.completions.create = create
    acquire = AsyncMock()
    with (
        patch.object(llm_mod, "_get_client", return_value=client),
        patch.object(llm_mod._rate_limiter, "acquire", acquire),
    ):
        await llm_mod.call_llm(model="openai/gpt-oss-120b", system="s", user="u")
    acquire.assert_awaited_once()
    assert sent["reasoning_effort"] == "low"
