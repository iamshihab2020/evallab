"""Token-cost estimation.

Rates target Groq's published per-token pricing so the dollar figure means
something even when actually running on Groq's free tier (where the bill is
$0). Unknown models silently return 0.0 — the run still works; the UI just
shows ``~$0.00`` and the user knows it's an unmapped model.
"""

from __future__ import annotations

# (input_usd_per_million, output_usd_per_million), from Groq's models page
# (console.groq.com/docs/models), read 2026-12-02. For reasoning models the hidden
# reasoning tokens are billed as output, and they are already counted in the
# completion_tokens this is called with.
RATES_PER_M_TOKENS: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-120b": (0.33, 0.71),
    "openai/gpt-oss-20b": (0.17, 0.36),
    # Retired by Groq on 2026-08-16. Kept so runs that used it still price correctly.
    "llama-3.3-70b-versatile": (0.59, 0.79),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Return USD cost for one model call given its token counts."""
    rates = RATES_PER_M_TOKENS.get(model)
    if rates is None:
        return 0.0
    in_rate, out_rate = rates
    return (input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate
