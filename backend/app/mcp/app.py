"""Creates the MCP servers and adds them to the FastAPI application.

Each server has its own address, for example /mcp/documents/. The transport is Streamable HTTP
without sessions: every request carries its own token and could go to another server process.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl

from app.auth.permissions import Permission
from app.config.settings import Settings
from app.core.resources import Resources
from app.mcp.auth import UserTokenVerifier
from app.mcp.servers import database, documents, graph, maintenance
from app.mcp.services import ToolServices

type RegisterTools = Callable[[MCPServer, ToolServices], None]

SERVERS: dict[str, RegisterTools] = {
    "documents": documents.register_tools,
    "database": database.register_tools,
    "graph": graph.register_tools,
    "maintenance": maintenance.register_tools,
}


class McpServers:
    def __init__(self, settings: Settings, get_resources: Callable[[], Resources]) -> None:
        services = ToolServices(settings, get_resources)
        self._settings = settings
        self._servers: dict[str, MCPServer] = {}
        for name in settings.mcp_server_names:
            server = MCPServer(
                f"plantops-{name}",
                version=settings.app_version,
                token_verifier=UserTokenVerifier(settings, get_resources),
                auth=AuthSettings(
                    issuer_url=AnyHttpUrl(settings.mcp.url),
                    # Our tokens come from /api/v1/auth/login, not from an OAuth server.
                    resource_server_url=None,
                    required_scopes=[Permission.READ.value],
                ),
            )
            SERVERS[name](server, services)
            self._servers[name] = server

    def mount(self, app: FastAPI) -> None:
        security = TransportSecuritySettings(
            allowed_hosts=self._settings.mcp.allowed_hosts,
            allowed_origins=self._settings.cors_origins,
        )
        for name, server in self._servers.items():
            transport = server.streamable_http_app(
                streamable_http_path="/",
                stateless_http=True,
                json_response=True,
                transport_security=security,
            )
            app.mount(f"/mcp/{name}", transport)

    @asynccontextmanager
    async def run(self) -> AsyncIterator[None]:
        """FastAPI does not start mounted applications itself. Call this in its lifespan."""
        async with AsyncExitStack() as running:
            for server in self._servers.values():
                await running.enter_async_context(server.session_manager.run())
            yield
