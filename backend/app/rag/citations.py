"""Connects the citation numbers in an answer to the chunks that were really retrieved.

The model only writes numbers. File names, locations and excerpts always come from our own
data, so the model cannot invent a source.
"""

import re
from dataclasses import dataclass

from app.rag.prompt import INSUFFICIENT_EVIDENCE
from app.retrieval.types import RetrievedChunk

# Matches [1], [1, 2] and the 【1】 style that some models use.
CITATION = re.compile(r"(\s*)[\[【](\d+(?:\s*,\s*\d+)*)[\]】]")


# The end of a sentence, together with the citations that follow it.
SENTENCE_END = re.compile(r"(?<=[.!?])(?!\d)((?:\s*\[\d+\])*)\s+")

# Parts of the Markdown that the prompt allows.
LIST_MARKER = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
HEADING = re.compile(r"^\s*#{1,6}\s")
# The line below the titles of a table, such as |---|---|
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$")


@dataclass(frozen=True)
class Citation:
    number: int
    chunk: RetrievedChunk


@dataclass(frozen=True)
class CitedAnswer:
    text: str
    citations: list[Citation]


def split_sentences(text: str) -> list[str]:
    """Split a checked answer. Every sentence and every row of a table keeps its citations."""
    sentences: list[str] = []
    lines = text.split("\n")
    for line, next_line in zip(lines, [*lines[1:], ""], strict=True):
        is_table_title = "|" in line and TABLE_RULE.match(next_line)
        if is_table_title or TABLE_RULE.match(line) or HEADING.match(line):
            # They state nothing, so they need no source.
            continue
        if line.lstrip().startswith("|"):
            sentences.append(line)
        else:
            sentences += SENTENCE_END.sub(r"\1\n", LIST_MARKER.sub("", line)).split("\n")
    return [sentence.strip() for sentence in sentences if sentence.strip()]


def measure_coverage(text: str) -> float:
    """Which share of the sentences cites a source? ``text`` must be a checked answer."""
    sentences = split_sentences(text)
    if not sentences:
        return 0.0
    return sum(bool(CITATION.search(sentence)) for sentence in sentences) / len(sentences)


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
