"""Shared test fixtures."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config.settings import Settings
from app.main import create_app


@pytest.fixture
def app() -> FastAPI:
    # _env_file=None keeps tests independent of the developer's own .env file.
    return create_app(Settings(_env_file=None, environment="test"))


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)
