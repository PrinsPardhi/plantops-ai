"""Collects all version 1 routes. New feature routers are added here."""

from fastapi import APIRouter, Depends

from app.api.v1 import agents, auth, chat, documents, graph, health, quality, search, users
from app.auth.permissions import Permission
from app.dependencies.auth import require

api_v1_router = APIRouter()
# These two contain the only routes that work without signing in.
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)

# Everything else needs at least this permission. Single routes can ask for more.
protected = APIRouter(dependencies=[Depends(require(Permission.READ))])
protected.include_router(documents.router)
protected.include_router(chat.router)
protected.include_router(agents.router)
protected.include_router(search.router)
protected.include_router(graph.router)
protected.include_router(quality.router)
protected.include_router(users.router)
api_v1_router.include_router(protected)
