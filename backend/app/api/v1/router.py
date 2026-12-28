"""Collects all version 1 routes. New feature routers are added here."""

from fastapi import APIRouter

from app.api.v1 import chat, documents, graph, health, search

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(documents.router)
api_v1_router.include_router(chat.router)
api_v1_router.include_router(search.router)
api_v1_router.include_router(graph.router)
