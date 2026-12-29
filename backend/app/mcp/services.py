"""Gives the tools access to the existing services, limited to the tenant of the caller."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy.exc import SQLAlchemyError

from app.config.settings import Settings
from app.core.exceptions import AppError
from app.core.request_context import tenant_id_var
from app.core.resources import Resources
from app.mcp.auth import get_current_tenant
from app.services.document_service import DocumentService
from app.services.graph_service import GraphService
from app.services.maintenance_service import MaintenanceService
from app.services.manufacturing_service import ManufacturingService
from app.services.rag_service import RagService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TenantServices:
    documents: DocumentService
    rag: RagService
    manufacturing: ManufacturingService
    maintenance: MaintenanceService
    graph: GraphService


class ToolServices:
    """Every tool runs inside ``async with services.open()``, so none can forget the rules."""

    def __init__(self, settings: Settings, get_resources: Callable[[], Resources]) -> None:
        self._settings = settings
        self._get_resources = get_resources

    @asynccontextmanager
    async def open(self) -> AsyncIterator[TenantServices]:
        """Apply the time limit, and turn expected errors into messages for the client."""
        resources = self._get_resources()
        try:
            async with (
                asyncio.timeout(self._settings.mcp.call_timeout_seconds),
                # Connects on first use, so tools without a database query do not need it.
                resources.session_factory() as session,
            ):
                tenant_id = get_current_tenant()
                tenant_id_var.set(tenant_id)
                await resources.rate_limiter.check_tool_call(tenant_id)
                rag = RagService(
                    retrieval=resources.retrieval, chat=resources.chat, tenant_id=tenant_id
                )
                yield TenantServices(
                    documents=DocumentService(
                        session,
                        tenant_id=tenant_id,
                        search_index=resources.search_index,
                        graph=resources.graph,
                        max_upload_bytes=self._settings.max_upload_bytes,
                    ),
                    rag=rag,
                    manufacturing=ManufacturingService(resources.session_factory, tenant_id),
                    maintenance=MaintenanceService(session, rag, tenant_id),
                    graph=GraphService(
                        resources.graph, tenant_id=tenant_id, settings=self._settings.graph
                    ),
                )
        except AppError as error:
            raise ToolError(error.message) from error
        except TimeoutError as error:
            raise ToolError("The tool took too long.") from error
        except (SQLAlchemyError, OSError) as error:
            logger.exception("A tool could not reach the database")
            raise ToolError("The data is not available right now.") from error
