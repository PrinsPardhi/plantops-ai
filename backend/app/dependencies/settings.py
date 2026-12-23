"""Injects settings into routes; tests can swap them with ``app.dependency_overrides``."""

from typing import Annotated

from fastapi import Depends

from app.config.settings import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]
