# Phase 5 — MCP Integration for PlantOps AI

Continue from the existing LangGraph multi-agent implementation.

## Objective

Introduce Model Context Protocol (MCP) to expose enterprise capabilities through standardized tools and resources.

LangGraph remains responsible for agent orchestration. MCP provides the standardized tool and resource integration layer.

## 1. MCP architecture

Implement MCP servers for:

### Document MCP Server
Tools:
- search_documents
- get_document
- get_document_metadata

### Database MCP Server
Tools:
- get_machine_history
- get_production_metrics
- get_maintenance_records

### Graph MCP Server
Tools:
- find_related_components
- find_incident_relationships
- find_machine_connections

### Maintenance MCP Server
Tools:
- get_maintenance_sop
- search_maintenance_actions

## 2. MCP implementation

Use the official maintained Python MCP SDK.

Demonstrate:
- MCP server creation
- MCP client integration
- Tool discovery
- Tool invocation
- Typed input validation
- Typed structured output
- Error handling
- Transport configuration

Use a suitable local transport for development and document how remote deployment would work.

## 3. LangGraph integration

Connect the MCP tools to appropriate agents.

The Supervisor should decide which agent needs which tools.

Do not duplicate existing business logic in MCP tool handlers.

MCP handlers should call existing application services.

## 4. Security

- Authenticate clients where required.
- Validate tool inputs.
- Enforce tenant and document permissions.
- Restrict database tools to read-only access.
- Apply timeouts.
- Restrict available tools.
- Never expose unrestricted database access.
- Require human approval for sensitive write actions.

## 5. Example workflow

User asks:

"Find the cooling failure history of EL-8 and recommend the maintenance SOP."

The agents should:
1. Discover relevant MCP tools.
2. Invoke maintenance and document tools.
3. Retrieve graph relationships if required.
4. Analyze the evidence.
5. Return a cited answer.

## 6. Testing

Test:
- Tool discovery
- Tool invocation
- Invalid inputs
- Permission failures
- Server unavailable
- Timeout
- Structured results
- LangGraph + MCP integration

## Acceptance criteria

Demonstrate an agent calling multiple MCP tools and combining their results.

Explain MCP client/server architecture, tool discovery and how it differs from normal function calling.

Stop after Phase 5.
