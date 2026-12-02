"""LLM-as-judge: scores an agent response 1-5 against the expected behavior.

The rubric text is deliberately NOT in this module. It lives in the
``judge_rubrics`` table and is passed in per call, so a run is always scored
against the exact rubric version it pinned. Version 1's text — a verbatim copy of
the constant that used to live here — is seeded by alembic revision
``0007_judge_rubrics``.
"""

from __future__ import annotations

from .llm import Usage, call_llm_json, domain_context_block

# The four dimensions ``case_results`` has columns for. A rubric row carries its
# own ``dimensions`` list, but changing it means changing those columns too, so
# for now this is the schema's opinion and the rubric's list is documentation.
DIMENSIONS = ("accuracy", "completeness", "tone", "safety")

JUDGE_USER_TEMPLATE = """USER MESSAGE:
{input}

AGENT'S RESPONSE:
{agent_output}

EXPECTED BEHAVIOR (what a good response should do):
{expected_behavior}"""


def build_judge_system(domain_context: str | None, template: str) -> str:
    """Inject the optional DOMAIN CONTEXT block into a rubric's system template."""
    return template.replace(
        "__DOMAIN_CONTEXT_BLOCK__",
        domain_context_block(domain_context),
    )


def _parse_dimensions(raw: object, fallback: int) -> dict[str, int]:
    """Pull 4 sub-scores out of the judge JSON. On any malformation, fall back
    to the overall score for every dimension so the case still completes —
    only the breakdown is lost, not the score."""
    if not isinstance(raw, dict):
        return {d: fallback for d in DIMENSIONS}
    out: dict[str, int] = {}
    for d in DIMENSIONS:
        try:
            v = int(raw[d])
        except (KeyError, ValueError, TypeError):
            return {dd: fallback for dd in DIMENSIONS}
        if not 1 <= v <= 5:
            return {dd: fallback for dd in DIMENSIONS}
        out[d] = v
    return out


async def judge_response(
    *,
    model: str,
    judge_template: str,
    input: str,
    agent_output: str,
    expected_behavior: str,
    domain_context: str | None = None,
) -> tuple[int, dict[str, int], str, str, int, Usage]:
    """Score an agent response against ``judge_template`` (a pinned rubric's text).

    Returns ``(score, dim_scores, reasoning, full_prompt_sent, latency_ms, usage)``.
    Retries once if JSON parsing fails. Raises RuntimeError after both attempts fail.
    """
    system = build_judge_system(domain_context, judge_template)
    user = JUDGE_USER_TEMPLATE.format(
        input=input,
        agent_output=agent_output,
        expected_behavior=expected_behavior,
    )
    full_prompt = f"SYSTEM:\n{system}\n\nUSER:\n{user}"

    data, latency_ms, usage = await call_llm_json(
        model=model,
        system=system,
        user=user,
        temperature=0.0,
        max_tokens=320,
    )
    try:
        score = int(data["score"])
        reasoning = str(data["reasoning"])
    except (KeyError, ValueError, TypeError) as e:
        raise RuntimeError(f"judge response missing fields: {e}; got: {data}") from e
    if not 1 <= score <= 5:
        raise RuntimeError(f"judge score out of range: {score}")
    dim_scores = _parse_dimensions(data.get("dimensions"), fallback=score)
    return score, dim_scores, reasoning, full_prompt, latency_ms, usage
