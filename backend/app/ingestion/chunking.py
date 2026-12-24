"""Cuts sections into chunks small enough to search precisely.

One vector for a whole manual would be too vague to match a specific question. Overlapping
chunks keep a sentence findable when it falls on the border between two chunks.
"""

from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.ingestion.loaders import Section


@dataclass(frozen=True)
class Chunk:
    index: int
    text: str
    location: str | None


def split_into_chunks(sections: list[Section], *, size: int, overlap: int) -> list[Chunk]:
    """Split each section separately, so a chunk always has exactly one location.

    ``size`` and ``overlap`` are numbers of characters.
    """
    # Tries to cut at paragraphs first, then lines, then sentences, then words.
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=size, chunk_overlap=overlap, separators=["\n\n", "\n", ". ", " ", ""]
    )
    pieces = [
        (text, section.location)
        for section in sections
        for text in splitter.split_text(section.text)
    ]
    return [Chunk(index, text, location) for index, (text, location) in enumerate(pieces)]
