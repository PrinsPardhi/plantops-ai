"""Cuts documents into parent sections and small child chunks.

One vector for a whole manual would be too vague to match a specific question, so the search
uses small chunks. Their larger parent section gives the model the surrounding text.
Overlapping chunks keep a sentence findable when it falls on the border between two chunks.
"""

from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.ingestion.loaders import Section


@dataclass(frozen=True)
class ParentSection:
    index: int
    text: str
    location: str | None
    # The child chunks, cut from exactly this text.
    chunks: list[str]


def split_into_parents(
    sections: list[Section], *, parent_size: int, chunk_size: int, chunk_overlap: int
) -> list[ParentSection]:
    """Split each section separately, so a parent always has exactly one location.

    All sizes are numbers of characters.
    """
    parent_splitter = _create_splitter(parent_size, overlap=0)
    chunk_splitter = _create_splitter(chunk_size, overlap=chunk_overlap)
    parents = [
        (text, section.location)
        for section in sections
        for text in parent_splitter.split_text(section.text)
    ]
    return [
        ParentSection(index, text, location, chunk_splitter.split_text(text))
        for index, (text, location) in enumerate(parents)
    ]


def _create_splitter(size: int, *, overlap: int) -> RecursiveCharacterTextSplitter:
    # Tries to cut at paragraphs first, then lines, then sentences, then words.
    return RecursiveCharacterTextSplitter(
        chunk_size=size, chunk_overlap=overlap, separators=["\n\n", "\n", ". ", " ", ""]
    )
