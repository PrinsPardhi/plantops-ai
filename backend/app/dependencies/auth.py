"""Finds out who sends a request, and checks what they may do.

A route or router states the permission it needs:
    APIRouter(dependencies=[Depends(require(Permission.READ))])
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import SecretStr

from app.auth.permissions import ROLE_PERMISSIONS, Permission, Role
from app.auth.tokens import NotSignedInError, read_token
from app.config.settings import Settings
from app.core.exceptions import AppError
from app.core.request_context import tenant_id_var
from app.core.resources import Resources
from app.dependencies.resources import ResourcesDep
from app.dependencies.settings import SettingsDep
from app.repositories.user_repository import find_user_by_id

# auto_error=False: a missing token gets our own error format.
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    tenant_id: str
    email: str
    role: Role
    # Passed on to the MCP servers. SecretStr keeps it out of logs.
    token: SecretStr

    @property
    def permissions(self) -> frozenset[Permission]:
        return ROLE_PERMISSIONS[self.role]


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: SettingsDep,
    resources: ResourcesDep,
) -> CurrentUser:
    if credentials is None:
        raise NotSignedInError
    return await authenticate(credentials.credentials, settings, resources)


async def authenticate(raw_token: str, settings: Settings, resources: Resources) -> CurrentUser:
    """Used by the API and by the MCP servers. Raises NotSignedInError."""
    token = read_token(raw_token, settings.auth)
    # A session of its own: a streamed answer would otherwise keep a database connection
    # occupied until its last word.
    async with resources.session_factory() as session:
        user = await find_user_by_id(session, token.user_id)
    if user is None or not user.is_active or user.token_version != token.version:
        raise NotSignedInError
    tenant_id_var.set(user.tenant_id)
    return CurrentUser(
        id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        role=Role(user.role),
        token=SecretStr(raw_token),
    )


CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


def require(permission: Permission) -> Callable[[CurrentUser], Awaitable[None]]:
    async def check(user: CurrentUserDep) -> None:
        if permission not in user.permissions:
            raise AppError("Your role does not allow this.", code="not_allowed", status_code=403)

    return check
