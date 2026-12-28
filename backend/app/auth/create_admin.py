"""Creates an admin. This is how the first user of a tenant gets in.

Run from backend/ with: .venv\\Scripts\\python.exe -m app.auth.create_admin you@example.com
The password is asked for, so it does not end up in the command history.
"""

import argparse
import asyncio
import getpass
import sys

from pydantic import SecretStr, ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.permissions import Role
from app.config.settings import Settings, get_settings
from app.core.exceptions import AppError
from app.schemas.user import CreateUserRequest
from app.services.user_service import UserService


async def create_admin(settings: Settings, tenant_id: str, request: CreateUserRequest) -> None:
    engine = create_async_engine(settings.sqlalchemy_url)
    try:
        async with async_sessionmaker(engine)() as session:
            await UserService(session, tenant_id=tenant_id).create(request)
    finally:
        await engine.dispose()


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Create a user with the role admin.")
    parser.add_argument("email")
    parser.add_argument("--tenant", default=settings.default_tenant_id)
    arguments = parser.parse_args()
    password = getpass.getpass("Password (at least 12 characters): ")
    if password != getpass.getpass("Repeat the password: "):
        sys.exit("The passwords are different.")
    try:
        request = CreateUserRequest(
            email=arguments.email, password=SecretStr(password), role=Role.ADMIN
        )
        asyncio.run(create_admin(settings, arguments.tenant, request))
    except ValidationError as error:
        # The full error text would repeat the input.
        sys.exit("\n".join(f"{item['loc'][0]}: {item['msg']}" for item in error.errors()))
    except AppError as error:
        sys.exit(error.message)
    print(f"Created admin {request.email} for tenant {arguments.tenant}.")


if __name__ == "__main__":
    main()
