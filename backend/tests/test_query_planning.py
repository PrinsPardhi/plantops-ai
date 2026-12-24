import json

import pytest

from app.retrieval.query_planning import QueryPlan, QueryPlanner, QueryPlanningError, QuestionType
from tests.fakes import FakeChat

pytestmark = pytest.mark.anyio

COMPARISON = "Compare EL-8 and EL-9 overheating incidents and identify the common cause."


async def make_plan(
    question: str, kind: str, queries: list[str], *, rewrites: int = 3, questions: int = 4
) -> QueryPlan:
    chat = FakeChat()
    # Models like to wrap JSON in Markdown.
    chat.plan = f"Sure!\n```json\n{json.dumps({'type': kind, 'queries': queries})}\n```"
    return await QueryPlanner(chat).plan(question, max_rewrites=rewrites, max_questions=questions)


async def test_simple_question_becomes_one_task_with_rewrites() -> None:
    plan = await make_plan("Why did EL-8 overheat?", "simple", ["EL-8 high temperature cause"])

    assert plan.question_type is QuestionType.SIMPLE
    assert len(plan.tasks) == 1
    assert plan.queries == ["Why did EL-8 overheat?", "EL-8 high temperature cause"]


async def test_rewrites_that_change_the_subject_are_dropped() -> None:
    suggestions = ["EL-9 overheating", "machine overheating", "el-8 overheating", " "]

    plan = await make_plan("Why did EL-8 overheat?", "simple", suggestions)

    assert plan.queries == ["Why did EL-8 overheat?", "el-8 overheating"]


async def test_complex_question_becomes_one_task_per_part() -> None:
    parts = ["EL-8 overheating incidents", "EL-9 overheating incidents", "Cooling system issues"]

    plan = await make_plan(COMPARISON, "complex", parts)

    assert plan.question_type is QuestionType.COMPLEX
    # The original question stays, so a poor split cannot lose what was asked.
    assert [task.question for task in plan.tasks] == [COMPARISON, *parts]


async def test_limits_and_duplicates() -> None:
    queries = ["one", "ONE", "two", "three"]

    assert (await make_plan("q", "simple", queries, rewrites=2)).queries == ["q", "one", "two"]
    assert (await make_plan("q", "complex", queries, questions=2)).queries == ["q", "one", "two"]
    assert (await make_plan("q", "simple", queries, rewrites=0)).queries == ["q"]


@pytest.mark.parametrize("reply", ["I cannot do that", "{}", '{"type": "odd", "queries": []}'])
async def test_unreadable_reply_is_reported(reply: str) -> None:
    chat = FakeChat()
    chat.plan = reply

    with pytest.raises(QueryPlanningError):
        await QueryPlanner(chat).plan("q", max_rewrites=3, max_questions=4)
