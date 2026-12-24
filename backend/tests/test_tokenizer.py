import pytest

from app.retrieval.tokenizer import tokenize


def test_codes_and_decimals_stay_in_one_piece() -> None:
    assert tokenize("Replace P-802 per SOP-COOL-004, max 3.5 bar.") == [
        "replac",
        "p-802",
        "per",
        "sop-cool-004",
        "max",
        "3.5",
        "bar",
    ]


@pytest.mark.parametrize(
    "forms",
    [
        "overheat overheats overheated overheating",
        "clog clogs clogged clogging",
        "machine machines",
        "replace replaced replacing",
        "assembly assemblies",
    ],
)
def test_word_forms_become_equal(forms: str) -> None:
    assert len(set(tokenize(forms))) == 1


def test_very_common_words_are_dropped() -> None:
    assert tokenize("What is it and why?") == []
