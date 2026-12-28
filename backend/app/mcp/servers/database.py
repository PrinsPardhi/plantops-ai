"""Database MCP server: reads manufacturing data with prepared, read-only queries.

There is no tool that accepts SQL.
"""

from datetime import date
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from app.core.exceptions import AppError
from app.manufacturing.queries import DataQuery, DataTable, QueryName
from app.mcp.schemas import (
    IncidentRecord,
    MachineCode,
    MachineHistory,
    MaintenanceRecord,
    MaintenanceRecords,
    ProductionMetrics,
    ProductionReport,
)
from app.mcp.services import ToolServices
from app.services.manufacturing_service import ManufacturingService

FromDate = Annotated[date | None, Field(description="First day, as YYYY-MM-DD")]
ToDate = Annotated[date | None, Field(description="Last day, as YYYY-MM-DD")]


def register_tools(server: MCPServer, services: ToolServices) -> None:
    @server.tool()
    async def get_machine_history(
        machine: MachineCode, date_from: FromDate = None, date_to: ToDate = None
    ) -> MachineHistory:
        """List the incidents of one machine with date, category, cause and downtime."""
        async with services.open() as tenant:
            code = await _find_machine(tenant.manufacturing, machine)
            table = await tenant.manufacturing.run_query(
                DataQuery(
                    name=QueryName.INCIDENTS, machines=[code], date_from=date_from, date_to=date_to
                )
            )
            return MachineHistory(machine=code, incidents=_to_models(table, IncidentRecord))

    @server.tool()
    async def get_production_metrics(
        machine: MachineCode, date_from: FromDate = None, date_to: ToDate = None
    ) -> ProductionReport:
        """Get monthly figures of one machine: hours, downtime, parts, scrap and OEE."""
        async with services.open() as tenant:
            code = await _find_machine(tenant.manufacturing, machine)
            table = await tenant.manufacturing.run_query(
                DataQuery(
                    name=QueryName.PRODUCTION, machines=[code], date_from=date_from, date_to=date_to
                )
            )
            return ProductionReport(months=_to_models(table, ProductionMetrics))

    @server.tool()
    async def get_maintenance_records(machine: MachineCode) -> MaintenanceRecords:
        """List the approved maintenance tasks of one machine, newest first."""
        async with services.open() as tenant:
            code = await _find_machine(tenant.manufacturing, machine)
            table = await tenant.manufacturing.run_query(
                DataQuery(name=QueryName.MAINTENANCE_TASKS, machines=[code])
            )
            return MaintenanceRecords(records=_to_models(table, MaintenanceRecord))


async def _find_machine(manufacturing: ManufacturingService, machine: str) -> str:
    """An unknown machine is an error. An empty list would look like "no incidents"."""
    code = machine.strip().upper()
    if not await manufacturing.has_machine(code):
        raise AppError(f"There is no machine {code}.", code="machine_not_found", status_code=404)
    return code


def _to_models[Model: BaseModel](table: DataTable, model: type[Model]) -> list[Model]:
    return [model.model_validate(dict(zip(table.columns, row, strict=True))) for row in table.rows]
