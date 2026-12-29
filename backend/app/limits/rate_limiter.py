"""Decides whether a request comes too soon after many others."""

import hashlib

from app.config.limits import LimitSettings
from app.core.exceptions import AppError
from app.limits.counters import Counter
from app.observability.metrics import LIMITED_REQUESTS


class LimitReachedError(AppError):
    def __init__(self, message: str, *, code: str, seconds_left: int) -> None:
        super().__init__(
            message, code=code, status_code=429, headers={"Retry-After": str(seconds_left)}
        )


class RateLimiter:
    def __init__(self, counter: Counter, settings: LimitSettings) -> None:
        self._counter = counter
        self._settings = settings

    async def check(self, name: str, who: str, limit: int, *, window_seconds: int = 60) -> None:
        """Count this request, and raise LimitReachedError if there were too many."""
        count = await self._counter.add(f"{name}:{who}", 1, window_seconds=window_seconds)
        if count.total > limit:
            LIMITED_REQUESTS.labels(name).inc()
            raise LimitReachedError(
                f"Too many requests. Try again in {_describe(count.seconds_left)}.",
                code="too_many_requests",
                seconds_left=count.seconds_left,
            )

    async def check_ai_request(self, user_id: str) -> None:
        await self.check("ai", user_id, self._settings.ai_requests_per_minute)

    async def check_upload(self, user_id: str) -> None:
        await self.check("upload", user_id, self._settings.uploads_per_minute)

    async def check_tool_call(self, tenant_id: str) -> None:
        await self.check("tool", tenant_id, self._settings.tool_calls_per_minute)

    async def check_password_change(self, user_id: str) -> None:
        window = self._settings.login_window_minutes * 60
        limit = self._settings.login_attempts
        await self.check("password", user_id, limit, window_seconds=window)

    async def check_login(self, email: str, address: str) -> None:
        """Counted before the password is checked, so parallel attempts cannot slip through."""
        window = self._settings.login_window_minutes * 60
        total = self._settings.login_attempts_total
        # The widest limits come last: blocked attempts of one computer do not count for others.
        for name, who, limit in (
            ("login", _hide(email, address), self._settings.login_attempts),
            ("login_address", _hide(address), total),
            ("login_email", _hide(email), total),
        ):
            await self.check(name, who, limit, window_seconds=window)

    async def forget_login(self, email: str, address: str) -> None:
        """After the right password, earlier typing errors no longer count."""
        await self._counter.reset(f"login:{_hide(email, address)}")


def _hide(*parts: str) -> str:
    """Redis does not need to know who signs in."""
    normalized = "\n".join(part.strip().lower() for part in parts)
    return hashlib.sha256(normalized.encode()).hexdigest()[:32]


def _describe(seconds: int) -> str:
    return f"{seconds} seconds" if seconds < 120 else f"{seconds // 60} minutes"
