"""Runs the agents on the golden dataset and records the experiment in LangSmith.

Run from backend/ with: .venv\\Scripts\\python.exe -m app.evaluation.agent_experiment --limit 5

Needs LANGSMITH_API_KEY as an environment variable, and DEEPINFRA_API_KEY and DEEPINFRA_MODEL.
LangSmith shows every step of the workflow and compares experiments with each other. This is the
only place that uses it: normal requests are traced with OpenTelemetry and Langfuse. The dataset
is fictional, so no company data leaves this computer.
"""

import argparse
import asyncio
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from langsmith import Client

from app.agents.events import AnswerEvent, FailedEvent
from app.agents.state import AgentContext
from app.config.settings import Settings
from app.core.resources import Resources, create_resources
from app.evaluation.benchmark import TENANT, Dataset, index_documents, load_dataset
from app.manufacturing.load_sample_data import load_sample_data
from app.services.agent_service import AgentService
from app.services.manufacturing_service import ManufacturingService

DATASET_NAME = "plantops-golden"


async def ask_agents(resources: Resources, settings: Settings, question: str) -> dict[str, Any]:
    context = AgentContext(
        run_id=uuid4(),
        tenant_id=TENANT,
        user_id=uuid4(),
        # An experiment must not change anything.
        can_create_tasks=False,
        chat=resources.chat,
        retrieval=resources.retrieval,
        graph=None,
        manufacturing=ManufacturingService(resources.session_factory, TENANT),
        tools=None,
        settings=settings.agents,
    )
    async for event in AgentService(resources.agent_workflow, context).start(question, []):
        if isinstance(event, AnswerEvent):
            response = event.response
            return {
                "answer": response.answer,
                "review": response.review_status,
                "cited_files": sorted({c.title for c in response.citations if c.document_id}),
                "failed": False,
            }
        if isinstance(event, FailedEvent):
            return {"answer": "", "error": event.error.code, "cited_files": [], "failed": True}
    return {"answer": "", "cited_files": [], "failed": True}


def finished(outputs: dict[str, Any]) -> dict[str, Any]:
    return {"key": "finished", "score": not outputs["failed"]}


def cited_relevant_files(
    outputs: dict[str, Any], reference_outputs: dict[str, Any]
) -> dict[str, Any]:
    """Which share of the relevant documents does the answer cite?"""
    relevant = set(reference_outputs["relevant_files"])
    score = len(relevant & set(outputs["cited_files"])) / len(relevant)
    return {"key": "cited_relevant_files", "score": score}


def to_examples(dataset: Dataset, limit: int) -> list[dict[str, Any]]:
    names = {document.id: document.file_name for document in dataset.documents}
    return [
        {
            "inputs": {"question": question.question},
            "outputs": {
                "answer": question.expected_answer,
                "relevant_files": [names[item] for item in question.relevant],
            },
            "metadata": {"type": question.type},
        }
        for question in dataset.questions[:limit]
    ]


async def run(limit: int) -> None:
    client = Client()
    dataset = load_dataset()
    name = f"{DATASET_NAME}-{limit}"
    if not client.has_dataset(dataset_name=name):
        client.create_dataset(name, description="Fictional questions of PlantOps AI")
        client.create_examples(dataset_name=name, examples=to_examples(dataset, limit))

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings = Settings(
            embedding_provider="local",
            database_url=f"sqlite+aiosqlite:///{Path(folder).as_posix()}/experiment.db",
            qdrant_url=":memory:",
        )
        settings.graph.enabled = False
        settings.mcp.enabled = False
        settings.retrieval.dense_score_threshold = -1
        resources = create_resources(settings)
        try:
            await index_documents(resources, dataset)
            async with resources.session_factory() as session:
                await load_sample_data(session, TENANT)

            async def target(inputs: dict[str, Any]) -> dict[str, Any]:
                return await ask_agents(resources, settings, inputs["question"])

            # Switches tracing on for these runs only.
            results = await client.aevaluate(
                target,
                data=name,
                evaluators=[finished, cited_relevant_files],
                experiment_prefix=f"agents-{settings.app_version}",
                metadata={"model": settings.deepinfra_model},
            )
            print(f"Finished: {results.experiment_name}")
        finally:
            await resources.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the agents as a LangSmith experiment.")
    parser.add_argument("--limit", type=int, default=5, help="Number of questions")
    arguments = parser.parse_args()
    settings = Settings()
    if not (os.environ.get("LANGSMITH_API_KEY") and settings.deepinfra_api_key):
        print("Set LANGSMITH_API_KEY as an environment variable and DEEPINFRA_API_KEY in .env.")
        return 1
    logging.disable(logging.ERROR)
    asyncio.run(run(arguments.limit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
