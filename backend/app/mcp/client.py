"""MCP client: discovers and calls tools for the agents.

It only knows addresses, so the servers could also run somewhere else.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx2
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, TextContent
from opentelemetry.propagate import inject

from app.config.mcp import McpSettings
from app.core.exceptions import AppError
from app.core.middleware import REQUEST_ID_HEADER
from app.core.request_context import request_id_var
from app.observability.metrics import TOOL_CALLS
from app.observability.tracing import mark_failed, tracer

logger = logging.getLogger(__name__)

# The SDK reports failed connections as a group of errors from its background tasks.
CONNECTION_ERRORS = (MCPError, httpx2.HTTPError, OSError, ExceptionGroup)


@dataclass(frozen=True)
class ToolDescription:
    server: str
    name: str
    description: str
    # JSON schema of the arguments.
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class DiscoveredTools:
    tools: list[ToolDescription]
    unavailable_servers: list[str]


class McpToolClient:
    def __init__(
        self,
        settings: McpSettings,
        server_names: Sequence[str],
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.server_names = server_names
        # Tests replace it to reach the application without a network.
        self.transport = transport

    def for_user(self, token: str) -> "UserTools":
        return UserTools(self, token)


class UserTools:
    """Calls tools with the token of one user, so they have exactly that user's rights."""

    def __init__(self, client: McpToolClient, token: str) -> None:
        self._client = client
        self._token = token

    async def discover(self) -> DiscoveredTools:
        """Ask all servers at the same time. One that does not answer is only reported."""
        names = self._client.server_names
        results = await asyncio.gather(*(self._list_tools(name) for name in names))
        return DiscoveredTools(
            tools=[tool for tools in results if tools for tool in tools],
            unavailable_servers=[
                name for name, tools in zip(names, results, strict=True) if tools is None
            ],
        )

    async def call(self, tool: ToolDescription, arguments: dict[str, Any]) -> dict[str, Any]:
        """Return the structured result. The SDK checks it against the schema of the tool."""
        with tracer.start_as_current_span(
            f"tool.{tool.name}",
            attributes={"langfuse.observation.type": "tool"},
            record_exception=False,
            set_status_on_exception=False,
        ):
            try:
                content = await self._call(tool, arguments)
            except AppError as error:
                mark_failed(error)
                TOOL_CALLS.labels(tool.name, error.code).inc()
                raise
            TOOL_CALLS.labels(tool.name, "ok").inc()
            return content

    async def _call(self, tool: ToolDescription, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            async with self._connect(
                tool.server, self._client.settings.call_timeout_seconds
            ) as client:
                result = await client.call_tool(tool.name, arguments)
        except (*CONNECTION_ERRORS, TimeoutError) as error:
            _log_failure(tool.server, error)
            raise AppError(
                f"The tool {tool.name} is not available right now.",
                code="tool_unavailable",
                status_code=503,
            ) from error
        if result.is_error or result.structured_content is None:
            raise AppError(
                f"The tool {tool.name} failed. {_first_line(result)}",
                code="tool_failed",
                # Not a mistake of the user: the arguments came from a model.
                status_code=502,
            )
        content: dict[str, Any] = result.structured_content
        return content

    async def _list_tools(self, server: str) -> list[ToolDescription] | None:
        try:
            async with self._connect(
                server, self._client.settings.discovery_timeout_seconds
            ) as client:
                result = await client.list_tools()
        except (*CONNECTION_ERRORS, TimeoutError) as error:
            _log_failure(server, error)
            return None
        return [
            ToolDescription(server, tool.name, tool.description or "", tool.input_schema)
            for tool in result.tools
        ]

    @asynccontextmanager
    async def _connect(self, server: str, timeout_seconds: float) -> AsyncIterator[Client]:
        headers = {"Authorization": f"Bearer {self._token}"}
        # The same ID in the logs of both sides makes a call traceable.
        if request_id := request_id_var.get():
            headers[REQUEST_ID_HEADER] = request_id
        # Adds "traceparent", so the work of the server belongs to the same trace.
        inject(headers)
        url = f"{self._client.settings.url.rstrip('/')}/{server}/"
        async with (
            asyncio.timeout(timeout_seconds),
            httpx2.AsyncClient(
                transport=self._client.transport, headers=headers, timeout=timeout_seconds
            ) as http,
            Client(streamable_http_client(url, http_client=http)) as client,
        ):
            yield client


def _first_line(result: CallToolResult) -> str:
    text = next((item.text for item in result.content if isinstance(item, TextContent)), "")
    # "Error executing tool <name>: <reason>"
    reason = text.partition(": ")[2] or text
    return reason.partition("\n")[0][:300]


def _log_failure(server: str, error: BaseException) -> None:
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    logger.warning(
        "An MCP server did not answer",
        extra={"context": {"server": server, "error": type(error).__name__}},
    )
