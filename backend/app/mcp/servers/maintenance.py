"""Maintenance MCP server: finds procedures and past maintenance work. It changes nothing.

New maintenance tasks need the approval of a person, which only the Agents page can ask for.
"""

from mcp.server.mcpserver import MCPServer

from app.mcp.schemas import Passages, ResultLimit, SearchText
from app.mcp.servers.documents import to_passages
from app.mcp.services import ToolServices


def register_tools(server: MCPServer, services: ToolServices) -> None:
    @server.tool()
    async def get_maintenance_sop(topic: SearchText, limit: ResultLimit = 5) -> Passages:
        """Find the standard operating procedure (SOP) for a topic, such as cooling."""
        async with services.open() as tenant:
            return to_passages(await tenant.maintenance.find_procedures(topic, limit))

    @server.tool()
    async def search_maintenance_actions(query: SearchText, limit: ResultLimit = 5) -> Passages:
        """Search maintenance reports and records for work that was done in the past."""
        async with services.open() as tenant:
            return to_passages(await tenant.maintenance.find_actions(query, limit))
