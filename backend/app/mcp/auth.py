"""Checks the token of an MCP client. It is the same token that the API uses."""

from collections.abc import Callable

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken

from app.auth.tokens import NotSignedInError
from app.config.settings import Settings
from app.core.resources import Resources
from app.dependencies.auth import authenticate


class UserTokenVerifier:
    """The SDK calls this for every request, before any tool runs."""

    def __init__(self, settings: Settings, get_resources: Callable[[], Resources]) -> None:
        self._settings = settings
        self._get_resources = get_resources

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            user = await authenticate(token, self._settings, self._get_resources())
        except NotSignedInError:
            return None
        return AccessToken(
            token=token,
            client_id="plantops",
            subject=str(user.id),
            scopes=[permission.value for permission in user.permissions],
            claims={"tenant_id": user.tenant_id},
        )


def get_current_tenant() -> str:
    """The tenant always comes from the token. No tool has a parameter for it."""
    token = get_access_token()
    if token is None or not token.claims:
        raise NotSignedInError
    return str(token.claims["tenant_id"])
