"""Stops model calls that are too large, or that exceed the daily budget of a tenant.

This wraps any chat provider, so no caller can forget the limits.
"""

import math
from collections.abc import AsyncIterator

from app.ai.interfaces import ChatProvider, Prompt
from app.config.limits import LimitSettings
from app.core.exceptions import AppError
from app.core.request_context import tenant_id_var
from app.limits.counters import Counter
from app.limits.rate_limiter import LimitReachedError
from app.observability.metrics import LIMITED_REQUESTS

DAY = 24 * 60 * 60
# English text has about 4 characters per token, tables and other languages have fewer. The
# estimate is rather too high, and it also works for providers that do not report any numbers.
CHARACTERS_PER_TOKEN = 3


class BudgetedChat:
    """Implements ChatProvider."""

    def __init__(self, chat: ChatProvider, counter: Counter, settings: LimitSettings) -> None:
        self._chat = chat
        self._counter = counter
        self._settings = settings

    async def generate(self, prompt: Prompt) -> str:
        await self._start(prompt)
        answer = await self._chat.generate(prompt)
        await self._spend(len(answer))
        return answer

    async def stream(self, prompt: Prompt) -> AsyncIterator[str]:
        await self._start(prompt)
        length = 0
        try:
            async for text in self._chat.stream(prompt):
                length += len(text)
                yield text
        finally:
            # Also if the user leaves: the text was already paid for.
            await self._spend(length)

    async def _start(self, prompt: Prompt) -> None:
        length = len(prompt.system) + len(prompt.user)
        if _estimate(length) > self._settings.max_prompt_tokens:
            LIMITED_REQUESTS.labels("prompt_size").inc()
            raise AppError(
                "This needs more text than the AI model may receive at once. "
                "Ask about fewer documents or choose fewer sources.",
                code="prompt_too_long",
                status_code=413,
            )
        await self._spend(length, is_start=True)

    async def _spend(self, characters: int, *, is_start: bool = False) -> None:
        limit = self._settings.daily_tokens
        tenant_id = tenant_id_var.get()
        # Evaluations run without a tenant.
        if limit is None or tenant_id is None or not characters:
            return
        amount = _estimate(characters)
        count = await self._counter.add(f"tokens:{tenant_id}", amount, window_seconds=DAY)
        # The last call may exceed the budget a little, but no further one starts.
        if is_start and count.total - amount >= limit:
            LIMITED_REQUESTS.labels("tokens").inc()
            raise LimitReachedError(
                "Your plant has used its AI budget for today. "
                f"It is available again in {math.ceil(count.seconds_left / 3600)} hours.",
                code="token_budget_used",
                seconds_left=count.seconds_left,
            )


def _estimate(characters: int) -> int:
    return math.ceil(characters / CHARACTERS_PER_TOKEN)
