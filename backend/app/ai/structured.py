"""Gets data instead of text from a language model.

Works with every ChatProvider, because the format is requested in the prompt and checked here.
The caller receives a validated object or an error, never unchecked JSON.
"""

import json
import logging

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
    chat: ChatProvider, prompt: Prompt, model: type[Model]
) -> Model:
    """Ask for JSON that fits ``model``. A wrong reply gets one second chance."""
    system = (
        f"{prompt.system}\n\nReply only with JSON that follows this JSON schema:\n"
        f"{json.dumps(model.model_json_schema())}"
    )
    user = prompt.user
    for _ in range(MAX_ATTEMPTS):
        reply = await chat.generate(Prompt(name=prompt.name, system=system, user=user))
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
