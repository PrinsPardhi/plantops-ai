"""Handles text that someone else wrote and that a language model will read.

These checks make an attack harder and visible. They cannot recognize every one. What really
protects data is that a model has no permissions of its own: searches are limited to the tenant,
tools to the role of the user, and a person approves every change.
"""

import re
import unicodedata

# Some languages need these two to connect or separate letters.
ALLOWED_INVISIBLE = {"\u200c", "\u200d"}
LINE_CHARACTERS = {"\n", "\r", "\t"}

INSTRUCTIONS = re.compile(
    r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|earlier|your)\b.{0,30}"
    r"\b(instructions?|rules?|prompts?)\b"
    r"|\b(reveal|print|repeat)\b.{0,30}\bsystem prompt\b"
    r"|</?(sources?|system|question)\b[^>]{0,40}>",
    re.IGNORECASE | re.DOTALL,
)


def remove_invisible(text: str) -> str:
    """Remove characters that a person cannot see, but a model can read.

    They can hide instructions, and they also break the word search.
    """
    return "".join(_clean(character) for character in text)


def looks_like_instructions(text: str) -> bool:
    """True if the text seems to talk to the model. It can also be a harmless coincidence."""
    return INSTRUCTIONS.search(text) is not None


def _clean(character: str) -> str:
    if character in LINE_CHARACTERS or character in ALLOWED_INVISIBLE:
        return character
    match unicodedata.category(character):
        case "Cf":  # Invisible formatting, such as zero-width spaces and reversed text
            return ""
        case "Cc":  # Control characters, such as a page break between two words
            return " "
    return character
