"""The knowledge graph with a real Neo4j. Every query runs against the database.

Skipped if Neo4j is not running, unless REQUIRE_SERVICES=1 is set (as in CI). Each test uses its
own tenant and removes it afterwards, so your data is never touched.
"""

import json
import os
from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from neo4j import Driver, GraphDatabase
from neo4j.exceptions import ClientError, DriverError, Neo4jError

from app.config.graph import GraphSettings
from app.config.settings import Settings
from app.core.exceptions import AppError
from app.core.resources import Resources
from app.evaluation.graph_demo import PreparedExtractions
from tests.conftest import SAMPLE_DATA, sign_in, upload
from tests.fakes import FakeChat

MULTI_HOP = "Which other machines contain the component that caused incident INC-2026-0140?"
COMMON_CAUSE = "Which machines experienced cooling failures, and what common component caused them?"


class GraphChat(FakeChat):
    """Answers like FakeChat, but extracts the prepared facts."""

    def __init__(self) -> None:
        super().__init__()
        # The first words of an agent's system prompt, and its reply.
        self.agent_replies: dict[str, dict[str, Any]] = {}

    async def generate(self, prompt: Any) -> str:  # noqa: ANN401
        if prompt.system.startswith("You extract facts"):
            if self.error:
                raise self.error
            return await PreparedExtractions().generate(prompt)
        for start, reply in self.agent_replies.items():
            if prompt.system.startswith(start):
                self.prompts.append(prompt)
                return json.dumps(reply)
        return await super().generate(prompt)


@pytest.fixture(scope="session")
def driver() -> Iterator[Driver]:
    real = Settings()
    auth = (real.neo4j_user, real.neo4j_password.get_secret_value())
    with GraphDatabase.driver(real.neo4j_url, auth=auth, connection_timeout=2) as created:
        try:
            created.verify_connectivity()
        except (DriverError, Neo4jError) as error:
            if os.environ.get("REQUIRE_SERVICES"):
                raise
            pytest.skip(f"Neo4j is not running: {type(error).__name__}")
        yield created


@pytest.fixture
def settings(settings: Settings, driver: Driver) -> Iterator[Settings]:
    real = Settings()
    tenant_id = f"test-{uuid4()}"
    yield settings.model_copy(
        update={
            "default_tenant_id": tenant_id,
            "graph": GraphSettings(enabled=True),
            "neo4j_url": real.neo4j_url,
            "neo4j_user": real.neo4j_user,
            "neo4j_password": real.neo4j_password,
        }
    )
    driver.execute_query("MATCH (n {tenant_id: $tenant}) DETACH DELETE n", tenant=tenant_id)


@pytest.fixture
def chat() -> FakeChat:
    return GraphChat()


@pytest.fixture
def ids(client: TestClient) -> dict[str, str]:
    """Upload all sample documents. Maps file names to document IDs."""
    return {
        path.name: upload(client, path.name, path.read_bytes())
        for path in sorted(SAMPLE_DATA.iterdir())
    }


def get(client: TestClient, path: str, **parameters: str) -> Any:  # noqa: ANN401
    response = client.get(f"/api/v1/graph/{path}", params=parameters)
    assert response.status_code == 200, response.text
    return response.json()


def search(client: TestClient, question: str, **options: object) -> dict[str, Any]:
    response = client.post(
        "/api/v1/search", json={"question": question, "strategy": "graph", **options}
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def files(body: dict[str, Any]) -> set[str]:
    return {result["file_name"] for result in body["results"]}


def count_nodes(driver: Driver, settings: Settings) -> int:
    records = driver.execute_query(
        "MATCH (n {tenant_id: $tenant}) RETURN count(n) AS n", tenant=settings.default_tenant_id
    ).records
    return int(records[0]["n"])


def test_upload_builds_the_graph(client: TestClient, ids: dict[str, str]) -> None:
    report = client.get(f"/api/v1/documents/{ids['Machine overheating incident report.pdf']}")

    assert report.json()["graph_status"] == "ready"
    # The fourth prepared fact quotes a sentence that is not in the document.
    assert report.json()["graph_fact_count"] == 3


def test_entities_are_found_by_code_and_by_words(client: TestClient, ids: dict[str, str]) -> None:
    assert {"type": "Machine", "key": "EL-8", "name": "EL-8"} in get(
        client, "entities", text="What about machine el-8?"
    )
    found = {entity["key"] for entity in get(client, "entities", text="coolant filters")}
    assert found == {"F-80", "F-90"}


def test_relationships_name_their_source(client: TestClient, ids: dict[str, str]) -> None:
    facts = get(client, "relationships", key="EL-9", relation="EXPERIENCED")

    assert [(fact["source"], fact["target"]) for fact in facts] == [("EL-9", "INC-2026-0093")]
    assert facts[0]["document_id"] == ids["Incident INC-2026-0093.txt"]
    assert facts[0]["quote"].startswith("Incident report INC-2026-0093")
    assert len(get(client, "relationships", key="EL-9")) == 2


def test_duplicate_names_from_two_documents_become_one_node(
    client: TestClient, ids: dict[str, str]
) -> None:
    # The register writes "TV-20", the maintenance record "thermostatic valve TV-20".
    facts = get(client, "relationships", key="TV-20")

    assert {fact["target_name"] for fact in facts} == {"thermostatic valve TV-20"}
    assert len({fact["document_id"] for fact in facts}) == 2


def test_incident_exploration_combines_documents(client: TestClient, ids: dict[str, str]) -> None:
    incident = get(client, "incidents/INC-2026-0140")

    assert incident["machines"] == ["EL-6"]
    assert incident["components"] == ["thermostatic valve TV-20"]
    assert incident["maintenance_records"] == ["MR-2026-0911"]
    assert client.get("/api/v1/graph/incidents/INC-1999-0001").status_code == 404


def test_connection_between_machines(client: TestClient, ids: dict[str, str]) -> None:
    connection = get(client, "connection", first="EL-6", second="EL-12")

    assert connection["connected"] is True
    assert [fact["target"] for fact in connection["facts"]] == ["TV-20", "TV-20"]
    assert get(client, "connection", first="EL-3", second="EL-12")["connected"] is False


def test_shared_failures_compare_the_kind_of_component(
    client: TestClient, ids: dict[str, str]
) -> None:
    [shared] = get(client, "shared-failures")

    assert sorted(shared["machines"]) == ["EL-8", "EL-9"]
    assert sorted(shared["components"]) == ["coolant filter F-80", "coolant filter F-90"]


def test_multi_hop_question_reaches_documents_without_shared_words(
    client: TestClient, ids: dict[str, str]
) -> None:
    body = search(client, MULTI_HOP)

    assert {"Maintenance record MR-2026-0911.txt", "Component register.txt"} <= files(body)
    register = next(r for r in body["results"] if r["file_name"] == "Component register.txt")
    assert "EL-12 HAS_COMPONENT thermostatic valve TV-20" in register["facts"]
    assert body["diagnostics"]["graph_section_count"] >= 3
    assert body["diagnostics"]["warnings"] == []


def test_question_without_names_starts_from_the_text_results(
    client: TestClient, ids: dict[str, str]
) -> None:
    # More results than usual, because the fake models only count words and rank poorly.
    # app/evaluation/graph_demo.py asks the same question with real models.
    body = search(client, COMMON_CAUSE, top_k=10)

    facts = {fact for result in body["results"] for fact in result["facts"]}
    assert "EL-8 EXPERIENCED INC-2026-0127" in facts
    assert "INC-2026-0127 RELATED_TO coolant filter F-80" in facts
    assert "EL-9 EXPERIENCED INC-2026-0093" in facts
    assert "INC-2026-0093 RELATED_TO coolant filter F-90" in facts


def test_answer_combines_text_and_graph_with_citations(
    client: TestClient, chat: FakeChat, ids: dict[str, str]
) -> None:
    chat.answer = "EL-10 and EL-12 [1][2]."

    response = client.post("/api/v1/chat", json={"question": MULTI_HOP, "strategy": "graph"})

    assert len(response.json()["citations"]) == 2
    prompt = chat.prompts[-1].user
    assert "Relations: " in prompt
    assert "INC-2026-0140 RELATED_TO thermostatic valve TV-20" in prompt


def test_graph_agent_finds_connections_and_shared_failures(
    client: TestClient, chat: GraphChat, ids: dict[str, str]
) -> None:
    question = "Compare EL-8 and EL-9 incidents and identify the common failure pattern."
    chat.agent_replies = {
        "You are the supervisor": {
            "intent": "relationship_question",
            "tasks": [{"agent": "graph", "instruction": question}],
        },
        "You analyse evidence": {
            "findings": [{"statement": "Both had a coolant filter failure.", "evidence": [1, 2]}]
        },
        "You review findings": {"verdicts": [{"finding": 1, "supported": True}]},
    }

    text = client.post("/api/v1/agents/runs", json={"question": question}).text
    events = [json.loads(line[6:]) for line in text.splitlines() if line]

    [found] = [e for e in events if e.get("agent") == "graph" and e["status"] == "done"]
    assert found["sources"] == [
        "Relations of EL-8",
        "Relations of EL-9",
        "Connection between EL-8 and EL-9",
        "Failures on several machines",
    ]
    assert events[-1]["response"]["grounded"] is True
    evidence = chat.prompts[-1].user
    assert "Machines EL-8, EL-9 had incidents" in evidence
    assert "INC-2026-0093 RELATED_TO coolant filter F-90" in evidence or "F-90" in evidence


def test_graph_tools_of_the_mcp_server(
    client: TestClient, resources: Resources, ids: dict[str, str]
) -> None:
    assert resources.mcp_client is not None
    assert client.portal is not None
    tools = resources.mcp_client.for_user(client.headers["Authorization"].split()[1])
    found = {tool.name: tool for tool in client.portal.call(tools.discover).tools}

    def call(name: str, **arguments: str) -> dict[str, Any]:
        assert client.portal is not None
        return client.portal.call(tools.call, found[name], arguments)

    components = call("find_related_components", entity="INC-2026-0127")
    incident = call("find_incident_relationships", incident="inc-2026-0127")
    machines = call("find_machine_connections", first_machine="EL-8", second_machine="EL-9")

    assert any("F-80" in name for name in components["components"])
    assert incident["machines"] == ["EL-8"]
    assert machines["connected"] is True
    assert {"EL-8", "EL-9"} <= set(machines["shared_failures"][0]["machines"])
    with pytest.raises(AppError, match="does not contain"):
        call("find_incident_relationships", incident="INC-1999-0001")


def test_filters_also_apply_to_the_graph(client: TestClient, ids: dict[str, str]) -> None:
    allowed = ids["Incident INC-2026-0140.txt"]

    body = search(client, MULTI_HOP, document_ids=[allowed])

    assert {result["document_id"] for result in body["results"]} == {allowed}


def test_other_tenants_see_nothing(
    client: TestClient, settings: Settings, ids: dict[str, str]
) -> None:
    sign_in(client, settings, tenant_id=f"test-{uuid4()}", email="other@example.com")

    assert get(client, "entities", text="EL-8") == []
    assert get(client, "relationships", key="EL-8") == []
    assert get(client, "shared-failures") == []
    assert get(client, "connection", first="EL-6", second="EL-12")["connected"] is False
    assert search(client, MULTI_HOP)["results"] == []


def test_deletion_removes_only_the_statements_of_that_document(
    client: TestClient, driver: Driver, settings: Settings, ids: dict[str, str]
) -> None:
    client.delete(f"/api/v1/documents/{ids['Component register.txt']}").raise_for_status()

    # EL-6 is still known from the incident, EL-10 was only named in the register.
    assert get(client, "entities", text="EL-6 EL-10") == [
        {"type": "Machine", "key": "EL-6", "name": "EL-6"}
    ]
    assert len(get(client, "relationships", key="TV-20")) == 1

    for name, document_id in ids.items():
        if name != "Component register.txt":
            client.delete(f"/api/v1/documents/{document_id}").raise_for_status()
    assert count_nodes(driver, settings) == 0


def test_rebuilding_does_not_duplicate_facts(
    client: TestClient, driver: Driver, settings: Settings, ids: dict[str, str]
) -> None:
    before = count_nodes(driver, settings), len(get(client, "relationships", key="TV-20"))

    path = f"/api/v1/documents/{ids['Component register.txt']}/graph"
    assert client.post(path).status_code == 202

    after = count_nodes(driver, settings), len(get(client, "relationships", key="TV-20"))
    assert after == before


def test_failed_extraction_keeps_the_document_and_can_be_repeated(
    client: TestClient, chat: FakeChat
) -> None:
    chat.error = AppError("The AI provider is down.")
    path = SAMPLE_DATA / "Incident INC-2026-0093.txt"
    document_id = upload(client, path.name, path.read_bytes())

    document = client.get(f"/api/v1/documents/{document_id}").json()
    assert (document["status"], document["graph_status"]) == ("ready", "failed")
    assert document["graph_error"] == "The AI provider is down."

    chat.error = None
    client.post(f"/api/v1/documents/{document_id}/graph")
    assert client.get(f"/api/v1/documents/{document_id}").json()["graph_status"] == "ready"


def test_cypher_in_user_input_is_only_text(
    client: TestClient, driver: Driver, settings: Settings, ids: dict[str, str]
) -> None:
    before = count_nodes(driver, settings)

    attack = "EL-8'}) DETACH DELETE n //"
    assert get(client, "relationships", key=attack) == []

    assert count_nodes(driver, settings) == before


def test_reading_sessions_refuse_changes(app: FastAPI, client: TestClient) -> None:
    resources: Resources = app.state.resources
    assert resources.graph is not None
    assert client.portal is not None

    # Neo4j itself enforces this, even if a query template contained a mistake.
    with pytest.raises(AppError) as caught:
        client.portal.call(resources.graph._read, "CREATE (n:Machine) RETURN n")
    assert isinstance(caught.value.__cause__, ClientError)


def test_unreachable_neo4j_only_disables_the_graph(client: TestClient, app: FastAPI) -> None:
    text = "EL-8 has a coolant pump."
    resources: Resources = app.state.resources
    assert client.portal is not None
    upload(client, "note.txt", text.encode())
    client.portal.call(resources.neo4j.close)

    body = search(client, "Which pump does EL-8 have?")

    assert files(body) == {"note.txt"}
    assert "graph was not searched" in body["diagnostics"]["warnings"][0]
