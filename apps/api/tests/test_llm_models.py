"""Per-model request shaping in call_llm.

Reasoning models (gpt-oss) spend hidden reasoning tokens out of max_tokens. At
Groq's default effort a 320-token judge call ran out before emitting any JSON, so
call_llm pins a low effort for them — and must not send the parameter to models
that do not accept it.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.config import DEFAULT_MODEL
from src.services import llm as llm_mod
from src.services.retirements import retired_on_groq


class _RecordingCompletions:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] = {}

    async def create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
            usage=SimpleNamespace(prompt_tokens=3, completion_tokens=1),
        )


async def _sent_kwargs(model: str) -> dict[str, Any]:
    completions = _RecordingCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    with (
        patch.object(llm_mod, "_get_client", return_value=client),
        patch.object(llm_mod._rate_limiter, "acquire", new=AsyncMock()),
    ):
        await llm_mod.call_llm(model=model, system="s", user="u")
    return completions.kwargs


@pytest.mark.parametrize("model", sorted(llm_mod.REASONING_MODELS))
async def test_reasoning_models_get_low_effort(model: str) -> None:
    sent = await _sent_kwargs(model)
    assert sent["reasoning_effort"] == "low"


async def test_other_models_get_no_reasoning_effort() -> None:
    sent = await _sent_kwargs("some-non-reasoning-model")
    assert "reasoning_effort" not in sent


def test_default_model_is_current() -> None:
    assert retired_on_groq(DEFAULT_MODEL) is None
    assert retired_on_groq("llama-3.3-70b-versatile") is not None
