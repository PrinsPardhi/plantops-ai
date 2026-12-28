"""Signing in, and managing the users of a tenant."""

import asyncio
import logging
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import hash_password, verify_password
from app.core.exceptions import AppError
from app.models.user import User
from app.repositories.user_repository import UserRepository, find_user_by_email
from app.schemas.user import CreateUserRequest, UpdateUserRequest

logger = logging.getLogger(__name__)

# Checked when the address is unknown, so that the answer takes equally long. Otherwise the
# time would reveal who has an account.
_UNKNOWN_USER_HASH = hash_password("nobody has this password")


async def authenticate(session: AsyncSession, email: str, password: str) -> User:
    """Return the user, or raise the same error for every kind of failure."""
    user = await find_user_by_email(session, email.strip())
    stored = user.password_hash if user else _UNKNOWN_USER_HASH
    # Hashing takes a while. A thread keeps the server responsive.
    is_correct = await asyncio.to_thread(verify_password, password, stored)
    if user is None or not is_correct or not user.is_active:
        logger.warning(
            "Sign-in failed", extra={"context": {"user_id": str(user.id) if user else None}}
        )
        raise AppError(
            "The e-mail address or password is wrong.", code="login_failed", status_code=401
        )
    return user


class UserService:
    def __init__(self, session: AsyncSession, *, tenant_id: str) -> None:
        self._session = session
        self._tenant_id = tenant_id
        self._users = UserRepository(session, tenant_id)

    async def list_all(self) -> Sequence[User]:
        return await self._users.list_all()

    async def create(self, request: CreateUserRequest) -> User:
        user = User(
            tenant_id=self._tenant_id,
            email=request.email,
            password_hash=await _hash(request.password.get_secret_value()),
            role=request.role,
        )
        self._users.add(user)
        try:
            await self._session.commit()
        except IntegrityError as error:
            raise AppError(
                "This e-mail address is already in use.", code="duplicate_user", status_code=409
            ) from error
        await self._session.refresh(user)
        return user

    async def change_own_password(self, user_id: UUID, current: str, new: str) -> User:
        user = await self._get(user_id)
        # A forgotten open browser must not be enough to take over the account.
        if not await asyncio.to_thread(verify_password, current, user.password_hash):
            raise AppError("The current password is wrong.", code="wrong_password", status_code=409)
        await self._set_password(user, new)
        await self._session.commit()
        return user

    async def update(self, user_id: UUID, request: UpdateUserRequest, *, changed_by: UUID) -> User:
        user = await self._get(user_id)
        # Without this rule the last admin could lock everyone out.
        if user_id == changed_by and (request.role is not None or request.is_active is not None):
            raise AppError(
                "You cannot change your own role or block yourself.",
                code="own_account",
                status_code=409,
            )
        if request.role is not None:
            user.role = request.role
        if request.is_active is not None:
            user.is_active = request.is_active
        if request.password is not None:
            await self._set_password(user, request.password.get_secret_value())
        await self._session.commit()
        await self._session.refresh(user)
        return user

    async def _get(self, user_id: UUID) -> User:
        user = await self._users.get(user_id)
        if user is None:
            raise AppError("User not found.", code="user_not_found", status_code=404)
        return user

    async def _set_password(self, user: User, password: str) -> None:
        user.password_hash = await _hash(password)
        # Whoever knew the old password is signed out everywhere.
        user.token_version += 1


async def _hash(password: str) -> str:
    return await asyncio.to_thread(hash_password, password)
