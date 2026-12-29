"""Extraction, normalisation and validation of graph facts, without a database."""

import json
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.ai.interfaces import Prompt
from app.ai.structured import InvalidModelOutputError
from app.graph.extraction import GraphExtractor
from app.graph.normalization import create_entity
from app.graph.schema import DocumentGraph, EntityType
from app.graph.validation import SourceSection

DOCUMENT_ID = uuid4()
TEXT = (
    "Incident report INC-2026-0127. Machine: EL-8, Hall 2.\n"
    "The machine overheated because the coolant\nfilter F-80 was clogged."
)
SECTION = SourceSection(uuid4(), 0, TEXT)


class ScriptedChat:
    """Returns the given replies one after the other."""

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.prompts: list[Prompt] = []

    async def generate(self, prompt: Prompt) -> str:
        self.prompts.append(prompt)
        return self.replies.pop(0)

    async def stream(self, prompt: Prompt):  # type: ignore[no-untyped-def]  # noqa: ANN201
        yield await self.generate(prompt)


def relation(**changes: object) -> dict[str, Any]:
    """A correct proposal. Tests change one part to see it rejected."""
    return {
        "source": {"type": "Incident", "name": "INC-2026-0127"},
        "relation": "RELATED_TO",
        "target": {"type": "Component", "name": "coolant filter F-80"},
        "section": 0,
        "quote": "the coolant filter F-80 was clogged",
        "confidence": 0.9,
        **changes,
    }


async def extract(*relations: dict[str, Any], entities: Any = ()) -> DocumentGraph:  # noqa: ANN401
    reply = json.dumps({"entities": list(entities), "relations": list(relations)})
    extractor = GraphExtractor(ScriptedChat(reply), batch_size=8000, min_confidence=0.6)
    return await extractor.extract(DOCUMENT_ID, [SECTION])


def key_of(entity_type: EntityType, name: str, document_id: UUID = DOCUMENT_ID) -> str | None:
    entity = create_entity(entity_type, name, document_id=document_id)
    return entity.key if entity else None


@pytest.mark.parametrize("name", ["EL-8", "machine EL-8", "el-8", " Machine  EL-8 "])
def test_spellings_of_a_machine_become_one_entity(name: str) -> None:
    assert key_of(EntityType.MACHINE, name) == "EL-8"


def test_similar_codes_stay_apart() -> None:
    assert key_of(EntityType.MACHINE, "EL-1") != key_of(EntityType.MACHINE, "EL-11")


def test_names_without_a_code_are_compared_by_their_words() -> None:
    assert key_of(EntityType.PLANT, "Hall 2") == key_of(EntityType.PLANT, "the hall 2")
    assert key_of(EntityType.PLANT, "Hall 2") != key_of(EntityType.PLANT, "Hall 3")
    assert key_of(EntityType.MACHINE, "the machine") is None


def test_events_without_a_number_never_merge_across_documents() -> None:
    first = key_of(EntityType.INCIDENT, "overheating")

    assert first != key_of(EntityType.INCIDENT, "overheating", uuid4())


def test_a_code_cannot_have_the_wrong_type() -> None:
    assert key_of(EntityType.MACHINE, "INC-2026-0127") is None


@pytest.mark.anyio
async def test_a_correct_fact_keeps_its_source() -> None:
    graph = await extract(relation())

    [fact] = graph.facts
    assert (fact.source.key, fact.relation, fact.target.key) == (
        "INC-2026-0127",
        "RELATED_TO",
        "F-80",
    )
    assert fact.section_id == SECTION.id
    assert fact.target.terms == ("coolant", "filter")
    assert {mention.entity.key for mention in graph.mentions} == {"INC-2026-0127", "F-80"}
    assert graph.rejections == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"quote": "the coolant filter F-80 exploded"}, "quote is not in the document"),
        ({"section": 7}, "quote is not in the document"),
        ({"target": {"type": "Component", "name": "sensor T-81"}}, "not named in the document"),
        ({"target": {"type": "Machine", "name": "EL-8"}}, "wrong start or end"),
        ({"quote": "The machine overheated"}, "names neither entity"),
        ({"confidence": 0.3}, "too low"),
        ({"confidence": 7}, "invalid ProposedRelation: confidence"),
        ({"relation": "DESTROYED"}, "invalid ProposedRelation: relation"),
    ],
)
async def test_wrong_proposals_are_rejected(changes: dict[str, object], reason: str) -> None:
    graph = await extract(relation(**changes), relation())

    # The correct proposal next to it is not affected.
    assert len(graph.facts) == 1
    assert len(graph.rejections) == 1
    assert reason in graph.rejections[0]


@pytest.mark.anyio
async def test_duplicates_are_stored_once_with_the_best_confidence() -> None:
    other_spelling = relation(
        target={"type": "Component", "name": "F-80"}, confidence=0.7, quote="filter F-80"
    )

    graph = await extract(other_spelling, relation(), relation())

    # 0.9 is limited to 0.8, because the quote does not name the incident.
    assert [round(fact.confidence, 2) for fact in graph.facts] == [0.8]
    [component] = [m.entity for m in graph.mentions if m.entity.key == "F-80"]
    assert component.name == "coolant filter F-80"


@pytest.mark.anyio
async def test_a_quote_with_one_entity_is_less_certain() -> None:
    graph = await extract(relation(confidence=1.0))

    assert graph.facts[0].confidence == 0.8


@pytest.mark.anyio
async def test_entities_alone_are_extracted_too() -> None:
    entities = [
        {"type": "Plant", "name": "Hall 2", "section": 0},
        {"type": "Plant", "name": "Hall 9", "section": 0},
        {"type": "Spaceship", "name": "EL-8", "section": 0},
    ]

    graph = await extract(entities=entities)

    assert [mention.entity.name for mention in graph.mentions] == ["Hall 2"]
    assert len(graph.rejections) == 2


@pytest.mark.anyio
async def test_unreadable_output_gets_one_second_chance() -> None:
    valid = json.dumps({"entities": [], "relations": [relation()]})
    chat = ScriptedChat("I cannot do that", f"Here you are:\n```json\n{valid}\n```")
    extractor = GraphExtractor(chat, batch_size=8000, min_confidence=0.6)

    graph = await extractor.extract(DOCUMENT_ID, [SECTION])

    assert len(graph.facts) == 1
    assert "Your last reply was invalid" in chat.prompts[1].user

    stubborn = GraphExtractor(ScriptedChat("no", "no"), batch_size=8000, min_confidence=0.6)
    with pytest.raises(InvalidModelOutputError):
        await stubborn.extract(DOCUMENT_ID, [SECTION])


@pytest.mark.anyio
async def test_a_repeated_schema_does_not_count_as_no_facts() -> None:
    """Seen with a real model: it replied with the schema instead of data."""
    echo = json.dumps({"type": "object", "properties": {"entities": {"type": "array"}}})
    valid = json.dumps({"entities": [], "relations": [relation()]})
    extractor = GraphExtractor(ScriptedChat(echo, valid), batch_size=8000, min_confidence=0.6)

    assert len((await extractor.extract(DOCUMENT_ID, [SECTION])).facts) == 1


@pytest.mark.anyio
async def test_long_documents_are_sent_in_parts() -> None:
    empty = '{"entities": [], "relations": []}'
    chat = ScriptedChat(empty, empty)
    sections = [SourceSection(uuid4(), number, "x" * 700) for number in range(2)]

    await GraphExtractor(chat, batch_size=1000, min_confidence=0.6).extract(DOCUMENT_ID, sections)

    assert ['number="0"' in p.user for p in chat.prompts] == [True, False]
