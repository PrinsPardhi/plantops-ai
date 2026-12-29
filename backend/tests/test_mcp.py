"""The MCP servers and the client, connected through the real protocol without a network."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult

from app.agents.tools import AGENT_TOOLS
from app.auth.permissions import ROLE_PERMISSIONS, Role
from app.config.settings import Settings
from app.core.exceptions import AppError
from app.core.resources import Resources
from app.manufacturing.load_sample_data import load_sample_data
from app.mcp.client import McpToolClient, ToolDescription
from app.services.manufacturing_service import ManufacturingService
from tests.conftest import SAMPLE_DATA, sign_in, upload
from tests.test_agents import (
    ANALYSIS,
    SUPERVISOR,
    ScriptedChat,
    finding,
    run,
    steps,
)

TOOL_ARGUMENTS = "You fill in the arguments of a tool"
SOP_QUESTION = "Find the cooling failure history of EL-8 and recommend the maintenance SOP."
INITIALIZE = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}

type Call = Callable[..., CallToolResult]


@pytest.fixture
def chat() -> ScriptedChat:
    return ScriptedChat()


@pytest.fixture
def data(client: TestClient, resources: Resources) -> None:
    async def load() -> None:
        async with resources.session_factory() as session:
            await load_sample_data(session, "default")

    in_app(client, load)


def in_app[Result](client: TestClient, function: Callable[[], Awaitable[Result]]) -> Result:
    """Run in the event loop of the application."""
    assert client.portal is not None
    return client.portal.call(function)


@pytest.fixture
def call(client: TestClient, app: FastAPI) -> Call:
    """Calls a tool like any external MCP client would, with the user signed in to ``client``."""

    def call_tool(server: str, tool: str, **arguments: object) -> CallToolResult:
        async def send() -> CallToolResult:
            http = httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                headers={"Authorization": client.headers["Authorization"]},
            )
            url = f"http://127.0.0.1:8000/mcp/{server}/"
            async with http, Client(streamable_http_client(url, http_client=http)) as mcp_client:
                return await mcp_client.call_tool(tool, arguments)

        return in_app(client, send)

    return call_tool


def structured(result: CallToolResult) -> dict[str, Any]:
    assert not result.is_error, result.content
    content: dict[str, Any] = result.structured_content
    return content


def error_text(result: CallToolResult) -> str:
    assert result.is_error
    return str(result.content[0].text)  # type: ignore[union-attr]


def token_of(client: TestClient) -> str:
    return client.headers["Authorization"].removeprefix("Bearer ")


# --- Discovery ---


def test_tools_are_discovered_with_their_schemas(client: TestClient, resources: Resources) -> None:
    assert resources.mcp_client is not None
    found = in_app(client, resources.mcp_client.for_user(token_of(client)).discover)

    assert found.unavailable_servers == []
    # The graph is switched off in this test, so its server does not exist.
    assert {(tool.server, tool.name) for tool in found.tools} == {
        ("documents", "search_documents"),
        ("documents", "get_document"),
        ("documents", "get_document_metadata"),
        ("database", "get_machine_history"),
        ("database", "get_production_metrics"),
        ("database", "get_maintenance_records"),
        ("maintenance", "get_maintenance_sop"),
        ("maintenance", "search_maintenance_actions"),
    }
    history = next(tool for tool in found.tools if tool.name == "get_machine_history")
    assert history.input_schema["required"] == ["machine"]
    assert "incidents" in history.description
    # No tool lets the caller choose a tenant, or send a query of their own.
    parameters = {name for tool in found.tools for name in tool.input_schema["properties"]}
    assert not parameters & {"tenant", "tenant_id", "sql", "cypher"}


# --- Invocation and structured results ---


def test_documents_can_be_searched_and_read(
    client: TestClient, call: Call, el8_report: bytes
) -> None:
    document_id = upload(client, "EL-8.pdf", el8_report)

    found = structured(call("documents", "search_documents", query="EL-8 overheating", limit=2))
    text = structured(call("documents", "get_document", document_id=document_id, limit=1))
    metadata = structured(call("documents", "get_document_metadata", document_id=document_id))

    assert 1 <= len(found["passages"]) <= 2
    assert found["passages"][0]["document_id"] == document_id
    assert len(text["passages"]) == 1
    assert text["total_passages"] >= 1
    assert (metadata["file_name"], metadata["status"]) == ("EL-8.pdf", "ready")


@pytest.mark.usefixtures("data")
def test_manufacturing_data_is_typed(call: Call) -> None:
    history = structured(call("database", "get_machine_history", machine=" el-8"))
    metrics = structured(
        call("database", "get_production_metrics", machine="EL-8", date_from="2026-08-01")
    )
    records = structured(call("database", "get_maintenance_records", machine="EL-8"))

    assert history["incidents"] == [
        {
            "number": "INC-2026-0127",
            "machine": "EL-8",
            "occurred_on": "2026-08-12",
            "category": "overheating",
            "cause": "clogged coolant filter F-80",
            "downtime_hours": 46.0,
        }
    ]
    assert [month["downtime_hours"] for month in metrics["months"]] == [61.0]
    assert records == {"records": []}


def test_maintenance_tools_only_search_matching_documents(client: TestClient, call: Call) -> None:
    question = "coolant filter"
    nothing = structured(call("maintenance", "get_maintenance_sop", topic=question))
    for name in ("Cooling system SOP.md", "EL-8 maintenance report.pdf", "Component register.txt"):
        upload(client, name, (SAMPLE_DATA / name).read_bytes())

    procedures = structured(call("maintenance", "get_maintenance_sop", topic=question))
    actions = structured(call("maintenance", "search_maintenance_actions", query=question))

    assert nothing == {"passages": []}
    assert {hit["file_name"] for hit in procedures["passages"]} == {"Cooling system SOP.md"}
    assert {hit["file_name"] for hit in actions["passages"]} == {"EL-8 maintenance report.pdf"}


@pytest.mark.parametrize("name", ["Pump_SOP_v2.txt", "SOP-COOL-004.txt", "Repair procedures.txt"])
def test_procedures_are_recognised_by_their_name(client: TestClient, call: Call, name: str) -> None:
    upload(client, name, b"Clean the coolant filter every week.")

    result = structured(call("maintenance", "get_maintenance_sop", topic="coolant filter"))

    assert [passage["file_name"] for passage in result["passages"]] == [name]


# --- Invalid input and errors ---


@pytest.mark.usefixtures("data")
@pytest.mark.parametrize(
    ("server", "tool", "arguments", "message"),
    [
        ("documents", "search_documents", {}, "Field required"),
        ("documents", "search_documents", {"query": "x", "limit": 1000}, "less than or equal"),
        ("documents", "get_document", {"document_id": "../secret"}, "valid UUID"),
        ("database", "get_machine_history", {"machine": "EL-99"}, "There is no machine EL-99"),
        ("database", "get_machine_history", {"machine": "x' OR 1=1"}, "There is no machine"),
        ("database", "drop_tables", {}, "Unknown tool"),
    ],
)
def test_invalid_calls_are_refused(
    call: Call, server: str, tool: str, arguments: dict[str, object], message: str
) -> None:
    assert message in error_text(call(server, tool, **arguments))


def test_unexpected_errors_reveal_no_details(call: Call, monkeypatch: pytest.MonkeyPatch) -> None:
    async def crash(*_: object) -> None:
        raise ValueError("secret detail")

    monkeypatch.setattr(ManufacturingService, "has_machine", crash)

    assert "secret" not in error_text(call("database", "get_machine_history", machine="EL-8"))


def test_slow_tools_are_stopped(
    call: Call, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def hang(*_: object) -> None:
        await asyncio.sleep(60)

    monkeypatch.setattr(ManufacturingService, "has_machine", hang)
    monkeypatch.setattr(settings.mcp, "call_timeout_seconds", 0.1)

    result = call("database", "get_machine_history", machine="EL-8")

    assert "took too long" in error_text(result)


# --- Permissions ---


@pytest.mark.parametrize("server", ["documents", "database", "maintenance"])
def test_servers_need_a_valid_token(client: TestClient, server: str) -> None:
    accept = {"Accept": "application/json, text/event-stream", "Host": "127.0.0.1:8000"}
    for authorization in ("", "Bearer invalid"):
        response = client.post(
            f"/mcp/{server}/", json=INITIALIZE, headers={**accept, "Authorization": authorization}
        )
        assert response.status_code == 401


def test_servers_need_the_read_permission(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in(client, settings, role=Role.VIEWER, email="viewer@example.com")
    monkeypatch.setitem(ROLE_PERMISSIONS, Role.VIEWER, frozenset())

    response = client.post(
        "/mcp/documents/",
        json=INITIALIZE,
        headers={"Accept": "application/json, text/event-stream", "Host": "127.0.0.1:8000"},
    )

    assert response.status_code == 403


@pytest.mark.usefixtures("data")
def test_tools_only_see_the_tenant_of_the_token(
    client: TestClient, call: Call, settings: Settings, el8_report: bytes
) -> None:
    document_id = upload(client, "EL-8 maintenance report.pdf", el8_report)
    sign_in(client, settings, tenant_id="plant-b", email="b@example.com")

    for tool in ("get_document", "get_document_metadata"):
        result = call("documents", tool, document_id=document_id)
        assert "does not exist" in error_text(result)
    assert structured(call("documents", "search_documents", query="EL-8")) == {"passages": []}
    actions = call("maintenance", "search_maintenance_actions", query="EL-8")
    assert structured(actions) == {"passages": []}
    assert "no machine" in error_text(call("database", "get_machine_history", machine="EL-8"))


# --- The client ---


def test_unavailable_servers_are_reported(settings: Settings) -> None:
    # Nothing listens on port 9.
    options = settings.mcp.model_copy(update={"url": "http://127.0.0.1:9/mcp"})
    tools = McpToolClient(options, ["documents"]).for_user("token")

    found = asyncio.run(tools.discover())

    assert (found.tools, found.unavailable_servers) == ([], ["documents"])
    with pytest.raises(AppError, match="not available"):
        asyncio.run(tools.call(ToolDescription("documents", "search_documents", "", {}), {}))


def test_client_does_not_wait_for_a_hanging_server(settings: Settings) -> None:
    async def hang(_: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(60)
        return httpx2.Response(200)

    options = settings.mcp.model_copy(
        update={"discovery_timeout_seconds": 0.1, "call_timeout_seconds": 0.1}
    )
    tools = McpToolClient(options, ["graph"], httpx2.MockTransport(hang)).for_user("token")

    assert asyncio.run(tools.discover()).unavailable_servers == ["graph"]
    with pytest.raises(AppError, match="not available"):
        asyncio.run(tools.call(ToolDescription("graph", "any", "", {}), {}))


# --- Agents and MCP together ---


def task(agent: str, tool: str | None, instruction: str = "Do it") -> dict[str, Any]:
    return {"agent": agent, "instruction": instruction, "tool": tool}


@pytest.mark.usefixtures("data")
def test_agents_combine_the_results_of_several_tools(
    client: TestClient, chat: ScriptedChat
) -> None:
    name = "Cooling system SOP.md"
    upload(client, name, (SAMPLE_DATA / name).read_bytes())
    chat.replies[SUPERVISOR] = [
        {
            "intent": "investigation",
            "tasks": [
                task("sql", "get_machine_history", "Incidents of EL-8"),
                task("research", "get_maintenance_sop", "SOP for the cooling system"),
            ],
        }
    ]
    chat.tool_arguments = {
        "get_machine_history": {"machine": "EL-8"},
        "get_maintenance_sop": {"topic": "coolant filter", "limit": 1},
    }
    chat.replies[ANALYSIS] = [finding("EL-8 overheated. Follow the cooling system SOP.", 1, 2)]

    events = run(client, SOP_QUESTION)

    used = {(e["agent"], e["tool"]) for e in events if e["type"] == "step" and e["tool"]}
    assert used == {("sql", "get_machine_history"), ("research", "get_maintenance_sop")}
    response = events[-1]["response"]
    assert response["problems"] == []
    assert {source["title"] for source in response["citations"]} == {
        "Tool: get_machine_history",
        name,
    }
    # The page draws the rows of the tool instead of showing JSON.
    history = next(s for s in response["citations"] if s["kind"] == "data")
    assert "downtime_hours" in history["table"]["columns"]
    assert next(s for s in response["citations"] if s["title"] == name)["table"] is None
    # The supervisor saw the discovered tools, and the reviewer saw the results of both.
    assert "get_production_metrics (agent sql, needs: machine" in chat.prompts[0].system
    assert "clogged coolant filter F-80" in chat.prompts[-1].user


@pytest.mark.usefixtures("data")
def test_agents_only_use_tools_that_belong_to_them(
    client: TestClient, chat: ScriptedChat, el8_report: bytes
) -> None:
    upload(client, "EL-8.pdf", el8_report)
    question = "Why did EL-8 overheat?"
    chat.replies[SUPERVISOR] = [
        {
            "intent": "document_question",
            "tasks": [
                task("research", "get_machine_history", question),
                task("research", "delete_everything", question),
                task("research", "get_document", question),
            ],
        }
    ]

    events = run(client, question)

    # All three fall back to the agent's own search.
    assert steps(events).count("research") == 3
    assert all(event["tool"] is None for event in events if event["type"] == "step")


@pytest.mark.usefixtures("data")
def test_selected_documents_are_respected(
    client: TestClient, chat: ScriptedChat, el8_report: bytes
) -> None:
    selected = upload(client, "EL-8.pdf", el8_report)
    name = "Cooling system SOP.md"
    upload(client, name, (SAMPLE_DATA / name).read_bytes())
    chat.replies[SUPERVISOR] = [
        {
            "intent": "document_question",
            "tasks": [task("research", "search_documents", "coolant filter")],
        }
    ]

    events = run(client, "coolant filter", document_ids=[selected])

    [found] = [e for e in events if e.get("agent") == "research" and e["status"] == "done"]
    assert found["tool"] is None
    assert set(found["sources"]) == {"EL-8.pdf"}


def test_agents_work_without_the_tool_servers(
    client: TestClient, chat: ScriptedChat, resources: Resources, el8_report: bytes
) -> None:
    upload(client, "EL-8.pdf", el8_report)
    assert resources.mcp_client is not None
    resources.mcp_client.transport = httpx2.MockTransport(lambda _: httpx2.Response(503))
    chat.replies[SUPERVISOR] = [
        {
            "intent": "document_question",
            "tasks": [task("research", "search_documents", "Why did EL-8 overheat?")],
        }
    ]

    events = run(client)

    [supervisor] = [e for e in events if e.get("agent") == "supervisor" and e["status"] == "done"]
    assert "documents, database, maintenance" in supervisor["message"]
    assert events[-1]["response"]["grounded"] is True


@pytest.mark.usefixtures("data")
def test_wrong_arguments_are_corrected_or_reported(client: TestClient, chat: ScriptedChat) -> None:
    chat.replies[SUPERVISOR] = [
        {"intent": "data_question", "tasks": [task("sql", "get_machine_history")]}
    ]
    chat.replies[ANALYSIS] = [finding("One incident.", 1)]
    chat.replies[TOOL_ARGUMENTS] = [
        {"arguments": {"machine": "EL-99"}},
        {"arguments": {"machine": "EL-8"}},
    ]
    corrected = run(client)
    first, second = (p for p in chat.prompts if p.system.startswith(TOOL_ARGUMENTS))
    # The provider can enforce the exact arguments, and the second attempt knows what was wrong.
    assert first.json_schema is not None
    assert "machine" in first.json_schema["properties"]["arguments"]["required"]
    assert "no machine EL-99" not in first.user
    assert "no machine EL-99" in second.user

    chat.replies[TOOL_ARGUMENTS] = [{"arguments": {"machine": "EL-99"}}]
    failed = run(client)

    assert steps(corrected, "retrying") == ["sql"]
    assert corrected[-1]["response"]["grounded"] is True
    assert failed[-1]["response"]["problems"] == [
        "sql: The tool get_machine_history failed. There is no machine EL-99."
    ]


def test_every_allowed_tool_exists(client: TestClient, resources: Resources) -> None:
    assert resources.mcp_client is not None
    found = in_app(client, resources.mcp_client.for_user(token_of(client)).discover)
    graph_tools = {name for name, (_, kind) in AGENT_TOOLS.items() if kind == "graph"}

    assert set(AGENT_TOOLS) - graph_tools <= {tool.name for tool in found.tools}
    assert json.dumps([tool.input_schema for tool in found.tools])
