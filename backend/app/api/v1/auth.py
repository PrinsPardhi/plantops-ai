"""Sign-in endpoints."""

from fastapi import APIRouter

from app.auth.permissions import ROLE_PERMISSIONS, Role
from app.auth.tokens import TokenContent, create_token
from app.config.auth import AuthSettings
from app.dependencies.auth import CurrentUserDep
from app.dependencies.limits import ClientAddressDep, RateLimiterDep
from app.dependencies.resources import SessionDep
from app.dependencies.services import UserServiceDep
from app.dependencies.settings import SettingsDep
from app.models.user import User
from app.schemas.user import (
    ChangePasswordRequest,
    CurrentUserResponse,
    LoginRequest,
    LoginResponse,
)
from app.services.user_service import authenticate

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(
    request: LoginRequest,
    session: SessionDep,
    settings: SettingsDep,
    limiter: RateLimiterDep,
    address: ClientAddressDep,
) -> LoginResponse:
    """Exchange e-mail address and password for a token."""
    await limiter.check_login(request.email, address)
    user = await authenticate(session, request.email, request.password.get_secret_value())
    await limiter.forget_login(request.email, address)
    return _create_response(user, settings.auth)


@router.post("/password")
async def change_password(
    request: ChangePasswordRequest,
    current_user: CurrentUserDep,
    service: UserServiceDep,
    settings: SettingsDep,
    limiter: RateLimiterDep,
) -> LoginResponse:
    """Change the own password. All existing tokens stop working, so this returns a new one."""
    await limiter.check_password_change(str(current_user.id))
    user = await service.change_own_password(
        current_user.id,
        request.current_password.get_secret_value(),
        request.new_password.get_secret_value(),
    )
    return _create_response(user, settings.auth)


@router.get("/me")
async def read_current_user(user: CurrentUserDep) -> CurrentUserResponse:
    return CurrentUserResponse(
        id=user.id, email=user.email, role=user.role, permissions=sorted(user.permissions)
    )


def _create_response(user: User, settings: AuthSettings) -> LoginResponse:
    role = Role(user.role)
    return LoginResponse(
        access_token=create_token(TokenContent(user.id, user.token_version), settings),
        user=CurrentUserResponse(
            id=user.id, email=user.email, role=role, permissions=sorted(ROLE_PERMISSIONS[role])
        ),
    )
