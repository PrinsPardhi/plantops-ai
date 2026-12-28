"""Requests and responses for sign-in and user management."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from app.auth.permissions import Permission, Role

# Only catches typing errors. Whether an address exists can only be found out by writing to it.
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]
# SecretStr keeps the password out of logs. The upper limit stops very expensive hashing.
NewPassword = Annotated[SecretStr, Field(min_length=12, max_length=128)]


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: SecretStr = Field(max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: SecretStr = Field(max_length=128)
    new_password: NewPassword


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    role: Role
    is_active: bool
    created_at: datetime


class CurrentUserResponse(BaseModel):
    """The permissions let the page hide what the user may not do. The API checks them again."""

    id: UUID
    email: str
    role: Role
    permissions: list[Permission]


class LoginResponse(BaseModel):
    access_token: str
    user: CurrentUserResponse


class CreateUserRequest(BaseModel):
    email: Email
    password: NewPassword
    role: Role


class UpdateUserRequest(BaseModel):
    """Fields that are left out stay unchanged."""

    role: Role | None = None
    is_active: bool | None = None
    password: NewPassword | None = None
