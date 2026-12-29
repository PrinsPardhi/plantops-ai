"""Uses a second model while the first one fails."""

import logging
import time
from collections.abc import AsyncIterator

from app.ai.interfaces import ChatProvider, Prompt
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)


class FallbackChat:
    """Implements ChatProvider."""

    def __init__(self, first: ChatProvider, second: ChatProvider, *, pause_seconds: float) -> None:
        self._first = first
        self._second = second
        self._pause_seconds = pause_seconds
        self._paused_until = 0.0

    async def generate(self, prompt: Prompt) -> str:
        if self._is_first_available():
            try:
                return await self._first.generate(prompt)
            except AppError as error:
                self._pause(error)
        return await self._second.generate(prompt)

    async def stream(self, prompt: Prompt) -> AsyncIterator[str]:
        if self._is_first_available():
            has_started = False
            try:
                async for text in self._first.stream(prompt):
                    has_started = True
                    yield text
                return
            except AppError as error:
                self._pause(error)
                if has_started:
                    # The user already sees the beginning. Another model would not continue it.
                    raise
        async for text in self._second.stream(prompt):
            yield text

    def _is_first_available(self) -> bool:
        return time.monotonic() >= self._paused_until

    def _pause(self, error: AppError) -> None:
        self._paused_until = time.monotonic() + self._pause_seconds
        logger.warning("The fallback model takes over", extra={"context": {"reason": error.code}})
