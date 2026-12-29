"""Gets data instead of text from a language model.

Works with every ChatProvider: the format is requested in the prompt, enforced by the provider if it
can, and always checked here.
The caller receives a validated object or an error, never unchecked JSON.
"""

import json
import logging
from typing import Any

from pydantic import BaseModel, ValidationError

from app.ai.interfaces import ChatProvider, Prompt
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2


class InvalidModelOutputError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "The AI model returned an unreadable result.",
            code="ai_invalid_output",
            status_code=502,
        )


async def generate_structured[Model: BaseModel](
    chat: ChatProvider,
    prompt: Prompt,
    model: type[Model],
    *,
    schema: dict[str, Any] | None = None,
) -> Model:
    """Ask for JSON that fits ``model``. A wrong reply gets one second chance.

    ``schema`` can ask for more than ``model`` checks, if the caller checks the details itself.
    """
    schema = schema or model.model_json_schema()
    system = (
        f"{prompt.system}\n\nReply only with JSON that follows this JSON schema:\n"
        f"{json.dumps(schema)}"
    )
    user = prompt.user
    for _ in range(MAX_ATTEMPTS):
        reply = await chat.generate(
            Prompt(name=prompt.name, system=system, user=user, json_schema=schema)
        )
        try:
            return model.model_validate_json(_find_json(reply))
        except ValidationError as error:
            logger.warning(
                "The model returned invalid data",
                extra={"context": {"model": model.__name__, "errors": error.error_count()}},
            )
            # Names the wrong fields without repeating their content.
            problems = "; ".join(
                f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors()[:5]
            )
            user = f"{prompt.user}\n\nYour last reply was invalid: {problems}. Reply again."
    raise InvalidModelOutputError


def _find_json(reply: str) -> str:
    """Models often add a sentence or a Markdown code block around the JSON."""
    return reply[reply.find("{") : reply.rfind("}") + 1]
