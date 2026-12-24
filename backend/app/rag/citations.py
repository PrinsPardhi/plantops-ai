"""Connects the citation numbers in an answer to the chunks that were really retrieved.

The model only writes numbers. File names, locations and excerpts always come from our own
data, so the model cannot invent a source.
"""

import re
from dataclasses import dataclass

from app.rag.prompt import INSUFFICIENT_EVIDENCE
from app.retrieval.vector_store import RetrievedChunk

# Matches [1], [1, 2] and the 【1】 style that some models use.
CITATION = re.compile(r"(\s*)[\[【](\d+(?:\s*,\s*\d+)*)[\]】]")


@dataclass(frozen=True)
class Citation:
    number: int
    chunk: RetrievedChunk


@dataclass(frozen=True)
class CitedAnswer:
    text: str
    citations: list[Citation]


def resolve_citations(answer: str, chunks: list[RetrievedChunk]) -> CitedAnswer:
    """Keep valid citation numbers, remove invented ones and list the sources used.

    An answer without any valid citation cannot be checked by the reader, so it is replaced
    by the "insufficient evidence" message.
    """
    used_numbers: set[int] = set()

    def keep_valid_numbers(match: re.Match[str]) -> str:
        numbers = [int(number) for number in match.group(2).split(",")]
        valid = [number for number in numbers if 1 <= number <= len(chunks)]
        used_numbers.update(valid)
        if not valid:
            return ""
        return match.group(1) + "".join(f"[{number}]" for number in valid)

    text = CITATION.sub(keep_valid_numbers, answer).strip()
    if not used_numbers:
        return CitedAnswer(INSUFFICIENT_EVIDENCE, [])
    return CitedAnswer(
        text, [Citation(number, chunks[number - 1]) for number in sorted(used_numbers)]
    )
