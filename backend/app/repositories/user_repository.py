"""Database queries for users. Callers decide when to commit."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


class UserRepository:
    """Only sees the users of one tenant."""

    def __init__(self, session: AsyncSession, tenant_id: str) -> None:
        self._session = session
        self._tenant_id = tenant_id

    def add(self, user: User) -> None:
        self._session.add(user)

    async def get(self, user_id: UUID) -> User | None:
        return await self._session.scalar(
            select(User).where(User.tenant_id == self._tenant_id, User.id == user_id)
        )

    async def list_all(self) -> Sequence[User]:
        query = select(User).where(User.tenant_id == self._tenant_id).order_by(User.email)
        return (await self._session.scalars(query)).all()


async def find_user_by_email(session: AsyncSession, email: str) -> User | None:
    """For signing in, when the tenant is not known yet."""
    return await session.scalar(select(User).where(User.email == email.lower()))


async def find_user_by_id(session: AsyncSession, user_id: UUID) -> User | None:
    """For checking a token, when the tenant is not known yet."""
    return await session.get(User, user_id)
