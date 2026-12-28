# MCP

The Model Context Protocol (MCP) is a standard way to offer tools to AI applications. PlantOps AI uses it
on both sides: it offers its own services as tools, and its agents discover and call these tools.
LangGraph still decides which agent works when. MCP only connects agents and tools.

## Client and server

```
Agents page -> LangGraph workflow -> MCP client (app/mcp/client.py)
                                          |  Streamable HTTP + sign-in token
Other MCP clients ------------------------+
                                          v
               /mcp/documents/  /mcp/database/  /mcp/graph/  /mcp/maintenance/
                                          |
                                          v
                        existing services (app/services/), limited to the tenant
```

| Server | Tools |
| --- | --- |
| `documents` | `search_documents`, `get_document`, `get_document_metadata` |
| `database` | `get_machine_history`, `get_production_metrics`, `get_maintenance_records` |
| `graph` | `find_related_components`, `find_incident_relationships`, `find_machine_connections` |
| `maintenance` | `get_maintenance_sop`, `search_maintenance_actions` |

The `graph` server only exists if the knowledge graph is switched on. Documents have no type, so the
maintenance tools go by file name: `sop`, `procedure` or `instruction` for procedures, and `maintenance`,
`repair` or `service` for past work.

| File in `app/mcp/` | Responsibility |
| --- | --- |
| `servers/*.py` | The tools. They translate between MCP and the services, without business logic |
| `schemas.py` | Typed inputs and results. The SDK turns them into JSON schemas |
| `services.py` | Opens the services for the tenant of the caller, with a time limit and safe error messages |
| `auth.py` | Checks the token |
| `app.py` | Creates the servers and adds them to FastAPI |
| `client.py` | Discovers and calls tools for the agents |

## Difference to normal function calling

| Function calling | MCP |
| --- | --- |
| Tools are defined in the application that uses them | Tools belong to a server. Any MCP client can use them |
| The list of tools is part of the code | The client asks for the list while it runs (`tools/list`) |
| The application runs the function itself | The client sends a request (`tools/call`), and the server checks and runs it |

Both can be combined: a model still chooses the tool. MCP defines how tools are found and called.

## How agents use tools

*Find the cooling failure history of EL-8 and recommend the maintenance SOP.*

1. The supervisor asks all servers for their tools at the same time.
2. It gives `get_machine_history` to the SQL agent and `get_maintenance_sop` to the research agent.
3. Both agents fill in the arguments with the help of the schema, and call their tools in parallel.
4. The results become evidence. Analysis, review and citations work as described in [Agents](agents.md).

A tool is optional: without a fitting one, or if a server does not answer, an agent uses its own search.
If a call fails, the agent tries again with new arguments. After that, the answer names the problem.

## Security

- **Sign-in.** Every request needs the token of a user and the permission `read`. Without it, the server
  answers 401 or 403 before a tool runs.
- **Tenant.** It comes from the token. No tool has a parameter for it.
- **Read-only.** No tool changes data, and none accepts SQL or Cypher. New maintenance tasks still need an
  approval on the Agents page.
- **Fixed list of tools.** `AGENT_TOOLS` in `app/agents/tools.py` says which agent may use which tool.
  A server cannot add one by offering it.
- **Limits.** Inputs are validated, and discovery and calls have time limits.
- **Errors.** Expected errors have a clear message. Unexpected ones only appear in our log.

## Try it

Start the backend, then list and call the tools with the official client. Run this from `backend/`. It asks
for your password and does not show it:

```python
# try_mcp.py
import asyncio
from getpass import getpass

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

API = "http://127.0.0.1:8000"


async def main() -> None:
    account = {"email": input("E-mail: "), "password": getpass()}
    async with httpx2.AsyncClient() as http:
        token = (await http.post(f"{API}/api/v1/auth/login", json=account)).json()["access_token"]
        http.headers["Authorization"] = f"Bearer {token}"
        async with Client(streamable_http_client(f"{API}/mcp/database/", http_client=http)) as client:
            print([tool.name for tool in (await client.list_tools()).tools])
            result = await client.call_tool("get_machine_history", {"machine": "EL-8"})
            print(result.structured_content)


asyncio.run(main())
```

Other MCP clients need the address, for example `http://127.0.0.1:8000/mcp/documents/` with the slash at
the end, and the header `Authorization: Bearer <token>`.

## Remote deployment

The transport is Streamable HTTP without sessions, so it already works across machines and with several
server processes. To run the servers elsewhere:

1. Start the application there, behind HTTPS.
2. Set `PLANTOPS_MCP__ALLOWED_HOSTS` there to its host name, for example `["mcp.example.com"]`.
3. Set `PLANTOPS_MCP__URL` for the agents, for example `https://mcp.example.com/mcp`.

Both sides must use the same `PLANTOPS_AUTH__JWT_SECRET` and database. The agents pass on the token of the
user, so the address must only point to servers you control. For servers of other organisations, OAuth with
a separate token for each server would be the right choice.

## Known limits

- Like the other agents, the choice of tools has only been tested with prepared model replies.
- Clients cannot sign in with OAuth. They need a token from `/api/v1/auth/login`, which expires.
- The agents ask for the list of tools for every question. It is not cached.
