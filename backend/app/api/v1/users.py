"""User management for admins. Users are blocked, not deleted, so their traces stay readable."""

from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.auth.permissions import Permission
from app.dependencies.auth import CurrentUserDep, require
from app.dependencies.services import UserServiceDep
from app.schemas.user import CreateUserRequest, UpdateUserRequest, UserResponse

router = APIRouter(
    prefix="/users", tags=["users"], dependencies=[Depends(require(Permission.MANAGE_USERS))]
)


@router.get("")
async def list_users(service: UserServiceDep) -> list[UserResponse]:
    return [UserResponse.model_validate(user) for user in await service.list_all()]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_user(request: CreateUserRequest, service: UserServiceDep) -> UserResponse:
    return UserResponse.model_validate(await service.create(request))


@router.patch("/{user_id}")
async def update_user(
    user_id: UUID, request: UpdateUserRequest, service: UserServiceDep, admin: CurrentUserDep
) -> UserResponse:
    """Change the role, block or unblock a user, or set a new password."""
    user = await service.update(user_id, request, changed_by=admin.id)
    return UserResponse.model_validate(user)
