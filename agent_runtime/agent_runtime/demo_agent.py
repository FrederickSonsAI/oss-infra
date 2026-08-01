"""A small deterministic sales agent built on :class:`Runtime`.

This is the formalized RUNTIME_DEMO: a concrete, network-free agent that drives
the runtime to show the wired behavior end to end. A qualified lead produces a
proposal that contains the quote total; a NO_GO deal produces no settlement
section. The "llm" is a pure function of the prompt — no network, fully
deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

from agent_runtime.runtime import Runtime, RuntimeConfig


@dataclass(frozen=True)
class Lead:
    """A sales lead.

    Attributes:
        name: Lead/company name.
        budget: Stated USD budget.
        quote_total: USD total of the prepared quote.
    """

    name: str
    budget: float
    quote_total: float


def qualify(lead: Lead) -> str:
    """Return ``"GO"`` if the budget covers the quote, else ``"NO_GO"``."""
    return "GO" if lead.budget >= lead.quote_total else "NO_GO"


def proposal_prompt(lead: Lead) -> str:
    """Build the deterministic prompt the agent sends to the model."""
    return (
        f"PROPOSAL name={lead.name} budget={lead.budget:.2f} "
        f"quote={lead.quote_total:.2f} verdict={qualify(lead)}"
    )


def deterministic_llm(prompt: str, model: str) -> Tuple[str, int, int]:
    """A pure, deterministic stand-in for a model call.

    Parses the structured proposal prompt and renders a proposal. A ``GO``
    verdict includes a SETTLEMENT section quoting the total; a ``NO_GO`` verdict
    omits the settlement section entirely. Token counts are derived from the
    text so billing is deterministic.

    Returns:
        ``(response_text, prompt_tokens, completion_tokens)``.
    """
    fields = dict(
        part.split("=", 1) for part in prompt.split() if "=" in part
    )
    name = fields.get("name", "?")
    quote = float(fields.get("quote", "0"))
    verdict = fields.get("verdict", "NO_GO")

    lines = [f"PROPOSAL for {name}", f"VERDICT: {verdict}"]
    if verdict == "GO":
        lines.append(f"SETTLEMENT: total due ${quote:.2f}")
    else:
        lines.append("Deal does not qualify; no settlement prepared.")
    response = "\n".join(lines)

    prompt_tokens = len(prompt.split())
    completion_tokens = len(response.split())
    return response, prompt_tokens, completion_tokens


def make_runtime(config: RuntimeConfig) -> Runtime:
    """Construct a :class:`Runtime` wired to :func:`deterministic_llm`."""
    return Runtime(deterministic_llm, config)
