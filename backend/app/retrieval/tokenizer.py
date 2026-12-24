"""Splits text into comparable words for BM25.

Example:
    tokenize("Pump P-802 was overheating")  # ["pump", "p-802", "overheat"]
"""

import re

# Keeps codes such as "EL-8" and "SOP-COOL-004", and decimal numbers, in one piece.
WORD = re.compile(r"\w+(?:[-.]\w+)*")

# Words that appear in almost every text and say nothing about its topic.
STOP_WORDS = frozenset(
    "a an and are as at be been but by can could did do does for from had has have how i if in "  # noqa: SIM905
    "into is it its may not of on or shall should so than that the their them then there these "
    "they this to us was we were what when where which who why will with would you your".split()
)


def tokenize(text: str) -> list[str]:
    words = (match.group().lower() for match in WORD.finditer(text))
    return [_simplify(word) for word in words if word not in STOP_WORDS]


def _simplify(word: str) -> str:
    """Reduce word forms to one spelling: overheats, overheated, overheating -> overheat.

    The result does not have to be a real word ("machine" becomes "machin"), as long as all
    forms of a word end up the same. A few simple rules are used on purpose: the common
    Snowball stemmer turns "overheat" and "overheated" into two different words.
    """
    # Codes and numbers must stay exactly as they are.
    if not word.isalpha() or len(word) < 4:
        return word
    if word.endswith("ies"):
        word = word[:-3] + "y"
    elif word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    for ending in ("ing", "ed"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[: -len(ending)]
            break
    word = word.removesuffix("e")
    # clogged -> clogg -> clog
    if len(word) > 3 and word[-1] == word[-2]:
        word = word[:-1]
    return word
