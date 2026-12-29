"""Writes the final answer from the confirmed findings.

No language model is involved: rewriting the text could add claims that nobody has reviewed.
"""

from typing import Any

from app.agents.state import AgentState
from app.rag.citations import CITATION
from app.rag.prompt import INSUFFICIENT_EVIDENCE


async def answer(state: AgentState) -> dict[str, Any]:
    lines: list[str] = []
    used: set[int] = set()
    for finding in state["findings"]:
        # The model may have written numbers into the text, although it was asked not to.
        statement = CITATION.sub("", finding["statement"]).strip()
        numbers = "".join(f"[{number}]" for number in finding["evidence"])
        lines.append(f"{statement} {numbers}")
        used.update(finding["evidence"])
    return {
        "answer": _format(lines) or INSUFFICIENT_EVIDENCE,
        "citations": sorted(used),
        "stage": "finished",
    }


def _format(lines: list[str]) -> str:
    """Several findings are easier to read as a list."""
    return "\n".join(f"- {line}" for line in lines) if len(lines) > 1 else "".join(lines)
