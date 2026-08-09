"""Token-cost model for the Grafio vs native-tools benchmark.

The benchmark's whole point is to answer "does routing a code question through
the Grafio MCP server cost more or fewer billed tokens than letting the model
use native Grep/Read?" That question is only meaningful if we account for how
Anthropic actually bills an agent loop: a growing **prompt-cache prefix**.

Billing model (matches shared/prompt-caching.md):
  - The first time a token appears in a request's input it is written to the
    cache (``cache_creation``, billed at 1.25x input for the 5-minute TTL).
  - On every later turn that token is re-read from the cache (``cache_read``,
    billed at 0.1x input).
  - Generated tokens are billed as ``output`` (5x input) when produced, and
    then — because the next turn resends them as input — written to the cache
    once (cache_creation) and read thereafter.

So an agent loop with N tool calls pays, every turn, to re-read the entire
prefix accumulated so far. More tool-call round-trips ⇒ more turns ⇒ more
cache churn ⇒ more cost. That is exactly the lever the MCP-vs-native question
turns on, which is why a flat "sum the response sizes" count (what the existing
retrieval eval reports) cannot answer it.

Token estimation is char-based (``len(text) / 4``) and applied **identically**
to both arms, so the *relative* comparison is fair even though absolute counts
are approximate. The live A/B harness (live_ab.py) validates the absolute
numbers against real billed usage.
"""

from __future__ import annotations

from dataclasses import dataclass

# USD per 1,000,000 tokens. Sourced from the claude-api skill (2026-06).
PRICING: dict[str, dict[str, float]] = {
    "claude-opus-4-8": {"input": 5.00, "output": 25.00},
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},
    "claude-haiku-4-5": {"input": 1.00, "output": 5.00},
}

# Prompt-cache multipliers, relative to the base input price.
CACHE_WRITE_MULT = 1.25  # 5-minute TTL write
CACHE_READ_MULT = 0.10  # cache read


def estimate_tokens(text: str) -> int:
    """Approximate token count. ~4 chars/token, applied to both arms equally."""
    return max(0, len(text) // 4)


@dataclass
class Step:
    """One LLM request in an agent loop.

    ``fresh_input_tokens`` is content entering the context for the first time
    on this turn (the initial system+tools+user prompt on step 0; a tool result
    on later steps). ``output_tokens`` is what the model generates this turn
    (tool-call JSON + any prose, or the final answer).
    """

    fresh_input_tokens: int
    output_tokens: int
    label: str = ""


@dataclass
class SessionCost:
    cache_creation: int
    cache_read: int
    output: int
    usd: float

    @property
    def total_input(self) -> int:
        return self.cache_creation + self.cache_read


def account_session(steps: list[Step], model: str) -> SessionCost:
    """Account billed tokens + USD for an agent loop modelled as cached-prefix.

    cache_creation this turn = fresh input now + the previous turn's output
    (resent as input, written to cache for the first time). cache_read this
    turn = everything written on prior turns (the growing prefix).
    """
    if model not in PRICING:
        raise ValueError(f"unknown model {model!r}; known: {sorted(PRICING)}")
    price = PRICING[model]

    prefix = 0  # tokens already written to the cache by prior turns
    cache_creation = 0
    cache_read = 0
    output = 0

    prev_output = 0
    for step in steps:
        created = step.fresh_input_tokens + prev_output
        cache_creation += created
        cache_read += prefix
        output += step.output_tokens
        prefix += created
        prev_output = step.output_tokens

    usd = (
        cache_creation * price["input"] * CACHE_WRITE_MULT
        + cache_read * price["input"] * CACHE_READ_MULT
        + output * price["output"]
    ) / 1_000_000.0

    return SessionCost(
        cache_creation=cache_creation,
        cache_read=cache_read,
        output=output,
        usd=usd,
    )
