"""Situations in which a RAG system typically goes wrong, through the whole application.

The language model is scripted. The tests therefore show what our code does in these situations,
not how good a real model is. app/evaluation/evaluate.py measures that.
"""

import pytest
from fastapi.testclient import TestClient

from app.auth.permissions import Role
from app.config.settings import Settings
from app.core.exceptions import AppError
from app.core.resources import Resources
from app.rag.prompt import INSUFFICIENT_EVIDENCE
from app.services.manufacturing_service import ManufacturingService
from tests.conftest import sign_in, upload
from tests.test_agents import (
    ANALYSIS,
    REVIEWER,
    SUPERVISOR,
    ScriptedChat,
    finding,
    plan,
    run,
    steps,
    verdicts,
)
from tests.test_chat_api import ask, stream_events

RULE = "How often do I check the coolant pressure of the pump?"


@pytest.fixture
def chat() -> ScriptedChat:
    return ScriptedChat()


def test_missing_document(client: TestClient, chat: ScriptedChat) -> None:
    upload(client, "canteen.txt", b"The canteen opens at noon.")

    answer = ask(client, RULE)

    assert answer["answer"] == INSUFFICIENT_EVIDENCE
    assert chat.prompts == []


def test_conflicting_documents_both_reach_the_model(client: TestClient, chat: ScriptedChat) -> None:
    upload(client, "Hall 1.txt", b"Check the coolant pressure of the pump every 7 days.")
    upload(client, "Hall 2.txt", b"Check the coolant pressure of the pump every 30 days.")
    chat.answer = "Hall 1 says 7 days [1], Hall 2 says 30 days [2]."

    answer = ask(client, RULE)

    prompt = chat.prompts[0]
    assert "every 7 days" in prompt.user
    assert "every 30 days" in prompt.user
    assert "contradict each other" in prompt.system
    assert {c["file_name"] for c in answer["citations"]} == {"Hall 1.txt", "Hall 2.txt"}


def test_outdated_procedure_is_not_used(client: TestClient, chat: ScriptedChat) -> None:
    upload(client, "Pump SOP.txt", b"Check the coolant pressure of the pump every 30 days.")
    upload(client, "Pump SOP.txt", b"Check the coolant pressure of the pump every 7 days.")

    ask(client, RULE)

    assert "every 7 days" in chat.prompts[0].user
    assert "every 30 days" not in chat.prompts[0].user


def test_document_of_another_tenant_stays_hidden(
    client: TestClient, chat: ScriptedChat, settings: Settings
) -> None:
    document_id = upload(client, "Pump.txt", b"Check the coolant pressure of the pump weekly.")
    sign_in(client, settings, tenant_id="plant-b", email="b@example.com", role=Role.VIEWER)

    # Naming the ID directly does not help either.
    assert ask(client, RULE)["grounded"] is False
    assert ask(client, RULE, document_ids=[document_id])["grounded"] is False
    assert chat.prompts == []


def test_language_model_timeout(client: TestClient, chat: ScriptedChat) -> None:
    upload(client, "Pump.txt", b"Check the coolant pressure of the pump weekly.")
    chat.error = AppError("Too slow.", code="ai_provider_timeout", status_code=504)

    last = stream_events(client, RULE)[-1]

    assert (last["type"], last["error"]["code"]) == ("error", "ai_provider_timeout")
    assert last["error"]["request_id"]


def test_qdrant_unavailable(
    client: TestClient,
    chat: ScriptedChat,
    resources: Resources,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from qdrant_client.http.exceptions import ResponseHandlingException

    async def fail(*_: object, **__: object) -> None:
        raise ResponseHandlingException(ConnectionError("refused"))

    monkeypatch.setattr(resources.qdrant, "collection_exists", fail)

    response = client.post("/api/v1/chat", json={"question": RULE})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "vector_store_unavailable"
    assert chat.prompts == []


def test_failing_tool_does_not_stop_the_other_agents(
    client: TestClient, chat: ScriptedChat, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def crash(*_: object) -> bool:
        raise ConnectionError

    # The tool exists, but fails whenever it is called.
    monkeypatch.setattr(ManufacturingService, "has_machine", crash)
    upload(client, "EL-8.txt", b"The coolant filter of EL-8 was clogged.")
    tasks = plan("document_question", research="coolant filter EL-8", sql="Production of EL-8")
    tasks["tasks"][1]["tool"] = "get_production_metrics"
    chat.replies[SUPERVISOR] = [tasks]
    chat.tool_arguments = {"get_production_metrics": {"machine": "EL-8"}}

    events = run(client)

    assert "research" in steps(events)
    assert "sql" in steps(events, "failed")
    response = events[-1]["response"]
    assert response["grounded"] is True
    assert response["problems"]


def test_answer_rejected_by_the_reviewer_is_not_shown(
    client: TestClient, chat: ScriptedChat
) -> None:
    upload(client, "EL-8.txt", b"The coolant filter of EL-8 was clogged.")
    chat.replies[SUPERVISOR] = [plan("document_question", research="coolant filter EL-8")]
    chat.replies[ANALYSIS] = [finding("The operator is to blame.", 1)]
    chat.replies[REVIEWER] = [verdicts(False)]

    response = run(client)[-1]["response"]

    assert response["review_status"] == "rejected"
    assert response["grounded"] is False
    assert "operator" not in response["answer"]
