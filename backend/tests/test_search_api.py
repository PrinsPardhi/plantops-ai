"""The whole retrieval pipeline through the search endpoint."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config.retrieval import RetrievalStrategy
from app.config.settings import Settings
from app.core.exceptions import AppError
from tests.conftest import SAMPLE_DATA, upload
from tests.fakes import FakeChat, FakeEmbeddings, FakeReranker

QUESTION = "Why did machine EL-8 overheat?"


@pytest.fixture(autouse=True)
def documents(client: TestClient) -> None:
    for path in sorted(SAMPLE_DATA.iterdir()):
        upload(client, path.name, path.read_bytes())


def search(client: TestClient, question: str = QUESTION, **options: object) -> dict[str, Any]:
    response = client.post("/api/v1/search", json={"question": question, **options})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize(
    ("strategy", "stages", "last_score"),
    [
        ("dense", ["search"], "dense"),
        ("sparse", ["search"], "sparse"),
        ("hybrid", ["search"], "fusion"),
        ("hybrid_rerank", ["search", "rerank"], "rerank"),
        ("advanced", ["query_planning", "search", "rerank", "parent_context"], "rerank"),
    ],
)
def test_every_strategy_runs_its_own_stages(
    client: TestClient, chat: FakeChat, strategy: str, stages: list[str], last_score: str
) -> None:
    chat.plan = '{"type": "simple", "queries": ["EL-8 high temperature"]}'

    body = search(client, strategy=strategy)

    diagnostics = body["diagnostics"]
    assert diagnostics["strategy"] == strategy
    assert [stage["name"] for stage in diagnostics["stages"]] == stages
    assert diagnostics["warnings"] == []
    assert 0 < len(body["results"]) <= 5
    scores = [result["scores"][last_score] for result in body["results"]]
    assert scores == sorted(scores, reverse=True)


def test_hybrid_results_show_where_they_came_from(client: TestClient) -> None:
    best = search(client, strategy="hybrid")["results"][0]

    assert set(best["scores"]) == {"dense", "sparse", "fusion"}


def test_default_strategy_comes_from_the_settings(client: TestClient, settings: Settings) -> None:
    assert search(client)["diagnostics"]["strategy"] == settings.retrieval.strategy


def test_complex_question_gets_evidence_for_every_part(client: TestClient, chat: FakeChat) -> None:
    parts = ["EL-8 overheated coolant filter clogged", "EL-9 ejector drive belt cracks"]
    chat.plan = json.dumps({"type": "complex", "queries": parts})

    body = search(client, "Compare EL-8 and EL-9", strategy="advanced", top_k=3)

    assert body["diagnostics"]["question_type"] == "complex"
    assert body["diagnostics"]["queries"] == ["Compare EL-8 and EL-9", *parts]
    files = {result["file_name"] for result in body["results"]}
    assert {"EL-8 maintenance report.pdf", "EL-9 maintenance report.docx"} <= files


def test_parent_context_extends_the_chunk_without_changing_it(client: TestClient) -> None:
    body = search(client, strategy="advanced")

    parents = [result["parent_text"] for result in body["results"]]
    assert len(set(parents)) == len(parents)
    assert all(result["text"] in result["parent_text"] for result in body["results"])
    # The PDF page is longer than one chunk, so its parent really adds text.
    assert any(len(result["parent_text"]) > len(result["text"]) for result in body["results"])
    assert all(result["file_name"] in result["context"] for result in body["results"])


def test_answer_uses_the_parent_section(client: TestClient, chat: FakeChat) -> None:
    response = client.post("/api/v1/chat", json={"question": QUESTION, "strategy": "advanced"})

    citation = response.json()["citations"][0]
    assert citation["score_type"] == "rerank"
    assert citation["excerpt"] in chat.prompts[-1].user


def test_reranker_failure_keeps_the_hybrid_order(
    client: TestClient, reranker: FakeReranker
) -> None:
    expected = search(client, strategy="hybrid")["results"]
    reranker.error = AppError("The reranker is not available.")

    body = search(client, strategy="hybrid_rerank")

    assert body["results"] == expected
    assert "not reranked" in body["diagnostics"]["warnings"][0]


def test_planning_failure_searches_the_original_question(
    client: TestClient, chat: FakeChat
) -> None:
    chat.plan = "I would rather not."

    body = search(client, strategy="advanced")

    assert body["results"]
    assert body["diagnostics"]["queries"] == [QUESTION]
    assert "original question" in body["diagnostics"]["warnings"][0]


def test_hybrid_survives_one_failing_index(client: TestClient, embeddings: FakeEmbeddings) -> None:
    embeddings.error = AppError("The AI provider is down.", code="ai_down", status_code=503)

    body = search(client, strategy="hybrid")

    assert body["results"]
    assert "dense search failed" in body["diagnostics"]["warnings"][0]
    # Without a second index there is nothing left to answer from.
    response = client.post("/api/v1/search", json={"question": QUESTION, "strategy": "dense"})
    assert response.status_code == 503


def test_techniques_can_be_switched_off(client: TestClient, settings: Settings) -> None:
    for name in ("multi_query", "decomposition", "parent_context", "rerank"):
        setattr(settings.retrieval, f"{name}_enabled", False)

    body = search(client, strategy="advanced")

    assert [stage["name"] for stage in body["diagnostics"]["stages"]] == ["search"]


def test_minimum_reranker_score_can_leave_nothing(client: TestClient, settings: Settings) -> None:
    settings.retrieval.reranker_min_score = 2

    assert search(client)["results"] == []


def test_deleted_document_disappears_from_every_strategy(
    client: TestClient, chat: FakeChat
) -> None:
    documents = client.get("/api/v1/documents").json()["items"]
    report = next(d for d in documents if d["file_name"] == "EL-8 maintenance report.pdf")

    client.delete(f"/api/v1/documents/{report['id']}")

    for strategy in RetrievalStrategy:
        results = search(client, strategy=strategy, top_k=20)["results"]
        assert report["id"] not in {result["document_id"] for result in results}


def test_graph_strategy_without_a_graph_still_searches_the_text(client: TestClient) -> None:
    body = search(client, strategy="graph")

    assert body["results"]
    assert body["diagnostics"]["warnings"] == ["The knowledge graph is switched off."]
    assert client.get("/api/v1/graph/entities", params={"text": "EL-8"}).status_code == 503


def test_unknown_strategy_is_rejected(client: TestClient) -> None:
    response = client.post("/api/v1/search", json={"question": QUESTION, "strategy": "magic"})

    assert response.status_code == 422
