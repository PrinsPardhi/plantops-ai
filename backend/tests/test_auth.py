"""Sign-in, roles and the separation of tenants."""

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.auth.create_admin import create_admin
from app.auth.passwords import hash_password, verify_password
from app.auth.permissions import Role
from app.config.auth import AuthSettings
from app.config.settings import Settings
from app.schemas.user import CreateUserRequest
from tests.conftest import PASSWORD, sign_in, upload

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
USERS = "/api/v1/users"
PUBLIC_ROUTES = {("get", "/api/v1/health"), ("get", "/api/v1/ready"), ("post", LOGIN)}


def log_in(client: TestClient, email: str = "admin@example.com", password: str = PASSWORD) -> Any:  # noqa: ANN401
    return client.post(LOGIN, json={"email": email, "password": password})


def use_token(client: TestClient, response: Any) -> None:  # noqa: ANN401
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


def create_user(client: TestClient, role: str = "viewer") -> str:
    """Let the signed-in admin create user@example.com."""
    response = client.post(
        USERS, json={"email": "User@Example.com ", "password": PASSWORD, "role": role}
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_passwords_are_salted_and_checked() -> None:
    stored = hash_password(PASSWORD)

    assert PASSWORD not in stored
    assert stored != hash_password(PASSWORD)
    assert verify_password(PASSWORD, stored)
    assert not verify_password(PASSWORD + "x", stored)


def test_sign_in(client: TestClient) -> None:
    response = log_in(client, " ADMIN@example.com")
    use_token(client, response)

    user = client.get(ME).json()
    assert user == response.json()["user"]
    assert user["role"] == "admin"
    assert "manage_users" in user["permissions"]


def test_wrong_password_and_unknown_user_look_the_same(client: TestClient) -> None:
    wrong_password = log_in(client, "admin@example.com", "wrong")
    unknown_user = log_in(client, email="nobody@example.com")

    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json()["error"]["message"] == unknown_user.json()["error"]["message"]


def test_every_route_is_locked_unless_it_is_public(app: FastAPI, client: TestClient) -> None:
    """Also covers routes that are added later."""
    del client.headers["Authorization"]
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if (method, path) in PUBLIC_ROUTES:
                continue
            url = re.sub(r"{\w+}", str(uuid4()), path)
            assert client.request(method, url).status_code == 401, f"{method} {path}"
            checked += 1
    assert checked >= 15


def test_invalid_tokens_are_refused(client: TestClient, settings: Settings) -> None:
    assert settings.auth.jwt_secret is not None
    secret = settings.auth.jwt_secret.get_secret_value()
    now = datetime.now(UTC)
    claims = {
        "sub": client.get(ME).json()["id"],
        "ver": 0,
        "iat": now,
        "exp": now + timedelta(hours=1),
    }
    without_expiry = {name: value for name, value in claims.items() if name != "exp"}
    tokens = {
        "other secret": jwt.encode(claims, "x" * 40, algorithm="HS256"),
        "unsigned": jwt.encode(claims, "", algorithm="none"),
        "expired": jwt.encode({**claims, "exp": now - timedelta(seconds=1)}, secret, "HS256"),
        "never expires": jwt.encode(without_expiry, secret, "HS256"),
        "unknown user": jwt.encode({**claims, "sub": str(uuid4())}, secret, "HS256"),
        "no user ID": jwt.encode({**claims, "sub": "admin"}, secret, "HS256"),
        "nonsense": "abc",
    }

    for name, token in tokens.items():
        response = client.get(ME, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401, name

    # The same claims with the right signature are accepted, so the reasons above are real.
    valid = jwt.encode(claims, secret, "HS256")
    assert client.get(ME, headers={"Authorization": f"Bearer {valid}"}).status_code == 200


@pytest.mark.parametrize(
    ("role", "manages_documents", "manages_users"),
    [(Role.VIEWER, False, False), (Role.ENGINEER, True, False), (Role.ADMIN, True, True)],
)
def test_roles(
    client: TestClient,
    settings: Settings,
    role: Role,
    manages_documents: bool,
    manages_users: bool,
) -> None:
    document = f"/api/v1/documents/{upload(client, 'a.txt', b'Pump P-1')}"
    sign_in(client, settings, role=role, email="someone@example.com")

    assert client.get(document).status_code == 200
    assert client.post("/api/v1/search", json={"question": "pump"}).status_code == 200
    assert (client.get(USERS).status_code == 200) is manages_users
    assert (client.post(USERS, json={}).status_code != 403) is manages_users

    file = {"file": ("b.txt", b"Pump P-2")}
    uploaded = client.post("/api/v1/documents/upload", files=file)
    assert uploaded.status_code == (202 if manages_documents else 403)
    assert (client.post(f"{document}/graph").status_code != 403) is manages_documents
    assert client.delete(document).status_code == (204 if manages_documents else 403)


def test_tenants_are_separated(client: TestClient, settings: Settings) -> None:
    document_id = upload(client, "secret.txt", b"The coolant pump secret of plant A")
    user_id = create_user(client)
    sign_in(client, settings, tenant_id="plant-b", email="b@example.com")

    assert client.get("/api/v1/documents").json()["total"] == 0
    assert client.get(f"/api/v1/documents/{document_id}").status_code == 404
    assert client.delete(f"/api/v1/documents/{document_id}").status_code == 404
    for options in ({}, {"document_ids": [document_id]}):
        body = {"question": "coolant pump secret", **options}
        assert client.post("/api/v1/search", json=body).json()["results"] == []
        assert client.post("/api/v1/chat", json=body).json()["citations"] == []
    assert [user["email"] for user in client.get(USERS).json()] == ["b@example.com"]
    assert client.patch(f"{USERS}/{user_id}", json={"role": "admin"}).status_code == 404


def test_the_tenant_cannot_be_chosen_by_the_client(client: TestClient, settings: Settings) -> None:
    upload(client, "secret.txt", b"The coolant pump secret of plant A")
    sign_in(client, settings, tenant_id="plant-b", email="b@example.com")

    response = client.get(
        "/api/v1/documents", params={"tenant_id": "default"}, headers={"X-Tenant-ID": "default"}
    )

    assert response.json()["total"] == 0


def test_admin_creates_a_user_who_can_sign_in(client: TestClient) -> None:
    create_user(client)

    response = log_in(client, "user@example.com")

    assert response.json()["user"]["permissions"] == ["read"]
    listed = client.get(USERS)
    assert [user["email"] for user in listed.json()] == ["admin@example.com", "user@example.com"]
    assert "password" not in listed.text


def test_bad_accounts_are_rejected_without_repeating_the_password(client: TestClient) -> None:
    create_user(client)
    taken = {"email": "USER@example.com", "password": PASSWORD, "role": "viewer"}
    short = {"email": "x@example.com", "password": "short-pw", "role": "viewer"}

    assert client.post(USERS, json=taken).status_code == 409
    response = client.post(USERS, json=short)
    assert response.status_code == 422
    assert "short-pw" not in response.text
    assert client.post(USERS, json={**taken, "email": "no address"}).status_code == 422
    assert client.post(USERS, json={**taken, "role": "owner"}).status_code == 422


def test_changes_apply_to_tokens_that_already_exist(client: TestClient) -> None:
    user_url = f"{USERS}/{create_user(client, 'admin')}"
    token = log_in(client, "user@example.com").json()["access_token"]
    as_user = {"Authorization": f"Bearer {token}"}
    assert client.get(USERS, headers=as_user).status_code == 200

    client.patch(user_url, json={"role": "viewer"}).raise_for_status()
    assert client.get(USERS, headers=as_user).status_code == 403

    client.patch(user_url, json={"is_active": False}).raise_for_status()
    assert client.get(ME, headers=as_user).status_code == 401
    assert log_in(client, "user@example.com").status_code == 401

    client.patch(user_url, json={"is_active": True}).raise_for_status()
    assert client.get(ME, headers=as_user).status_code == 200
    client.patch(user_url, json={"password": "a-new-password"}).raise_for_status()
    assert client.get(ME, headers=as_user).status_code == 401
    assert log_in(client, "user@example.com", "a-new-password").status_code == 200


def test_changing_the_own_password(client: TestClient) -> None:
    def change(current: str) -> Any:  # noqa: ANN401
        body = {"current_password": current, "new_password": "a-new-password"}
        return client.post("/api/v1/auth/password", json=body)

    assert change("wrong").status_code == 409
    response = change(PASSWORD)

    assert response.status_code == 200
    assert client.get(ME).status_code == 401
    use_token(client, response)
    assert client.get(ME).status_code == 200
    assert log_in(client).status_code == 401


def test_admins_cannot_lock_themselves_out(client: TestClient) -> None:
    own_url = f"{USERS}/{client.get(ME).json()['id']}"

    assert client.patch(own_url, json={"is_active": False}).status_code == 409
    assert client.patch(own_url, json={"role": "viewer"}).status_code == 409
    assert client.patch(own_url, json={"password": "a-new-password"}).status_code == 200


def test_the_command_creates_an_admin(client: TestClient, settings: Settings) -> None:
    request = CreateUserRequest(
        email="first@example.com", password=SecretStr(PASSWORD), role=Role.ADMIN
    )
    assert client.portal is not None

    client.portal.call(create_admin, settings, "plant-c", request)

    use_token(client, log_in(client, "first@example.com"))
    assert [user["email"] for user in client.get(USERS).json()] == ["first@example.com"]


def test_nobody_can_sign_in_without_a_secret(client: TestClient, settings: Settings) -> None:
    settings.auth = AuthSettings()

    assert log_in(client).status_code == 503
    assert client.get(ME).status_code == 503
