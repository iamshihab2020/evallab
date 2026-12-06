"""Token-cost estimation.

Rates target Groq's published per-token pricing so the dollar figure means
something even when actually running on Groq's free tier (where the bill is
$0). A call is priced only when it went to Groq and its model is in the table
(``is_priced``). Anything else has an unknown cost: callers report it as
unknown, never as $0.00, which reads as "free".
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


def is_priced(model: str | None) -> bool:
    """True when this Groq model has a rate. Says nothing about other providers."""
    return model is not None and model in RATES_PER_M_TOKENS


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """USD cost of one Groq call from its token counts; 0.0 for an unpriced model,
    so check ``is_priced`` before showing the figure."""
    rates = RATES_PER_M_TOKENS.get(model)
    if rates is None:
        return 0.0
    in_rate, out_rate = rates
    return (input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate
