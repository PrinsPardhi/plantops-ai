import pytest

from app.core.exceptions import AppError
from app.ingestion.chunking import ParentSection
from app.ingestion.contextualization import ModelContextualizer, TemplateContextualizer
from tests.fakes import FakeChat

pytestmark = pytest.mark.anyio

SECTIONS = [
    ParentSection(0, "The flow was too low.", "Page 1", []),
    ParentSection(1, "The filter was replaced.", None, []),
]


async def test_template_uses_only_known_facts() -> None:
    contexts = await TemplateContextualizer().describe(
        SECTIONS, file_name="report.pdf", title="Report EL-8"
    )

    assert contexts == ["report.pdf | Report EL-8 | Page 1", "report.pdf | Report EL-8"]


async def test_model_description_is_added_to_the_template() -> None:
    chat = FakeChat()
    chat.answer = "About the coolant flow of EL-8."

    contexts = await ModelContextualizer(chat).describe(
        SECTIONS, file_name="report.pdf", title=None
    )

    assert contexts[0] == "report.pdf | Page 1\nAbout the coolant flow of EL-8."
    assert "The flow was too low." in chat.prompts[0].user


async def test_model_failure_falls_back_to_the_template() -> None:
    chat = FakeChat()
    chat.error = AppError("Too slow.")

    contexts = await ModelContextualizer(chat).describe(
        SECTIONS, file_name="report.pdf", title=None
    )

    assert contexts == ["report.pdf | Page 1", "report.pdf"]
