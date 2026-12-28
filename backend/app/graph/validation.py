"""Decides which proposals of the language model become facts.

Models invent things, so a relation is only accepted if all of these are true:
1. Relation type and direction are allowed by the schema.
2. The quote really appears in the section it was taken from.
3. Both entities are named in the document, and at least one of them in the quote.
4. The confidence is high enough.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from app.graph.normalization import create_entity, find_codes
from app.graph.schema import ENDPOINTS, DocumentGraph, Entity, EntityType, Fact, Mention
from app.retrieval.tokenizer import tokenize

if TYPE_CHECKING:
    from app.graph.extraction import EntityReference, Extraction, ProposedRelation

# The machine is often only named in the title of a report. Such facts are plausible, but less
# certain than a sentence that names both entities.
CONFIDENCE_WITH_ONE_ENTITY_IN_QUOTE = 0.8


@dataclass(frozen=True)
class SourceSection:
    id: UUID
    number: int
    text: str


def validate_proposals(
    extraction: Extraction,
    sections: Sequence[SourceSection],
    *,
    document_id: UUID,
    min_confidence: float,
    rejections: list[str],
) -> DocumentGraph:
    validator = _Validator(sections, document_id, min_confidence, rejections)
    for proposal in extraction.entities:
        validator.add_entity(proposal.type, proposal.name)
    for relation in extraction.relations:
        validator.add_relation(relation)
    return DocumentGraph(
        list(validator.mentions.values()), list(validator.facts.values()), rejections
    )


class _Validator:
    def __init__(
        self,
        sections: Sequence[SourceSection],
        document_id: UUID,
        min_confidence: float,
        rejections: list[str],
    ) -> None:
        self._sections = {section.number: section for section in sections}
        self._document_id = document_id
        self._min_confidence = min_confidence
        self._rejections = rejections
        self._entities: dict[str, Entity] = {}
        # Dictionaries drop duplicates: the same proposal has the same key.
        self.mentions: dict[tuple[str, UUID], Mention] = {}
        self.facts: dict[tuple[str, str, str, UUID], Fact] = {}

    def add_entity(self, entity_type: EntityType, name: str) -> Entity | None:
        entity = create_entity(entity_type, name, document_id=self._document_id)
        if entity is None:
            self._reject(f"{entity_type} has no usable name")
            return None
        known = self._entities.get(entity.key)
        if known and known.type is not entity.type:
            self._reject(f"{entity.type} was already recognised as {known.type}")
            return None
        named_in = [s for s in self._sections.values() if _is_named_in(entity, s.text)]
        if not named_in:
            self._reject(f"{entity_type} is not named in the document")
            return None
        if known is None or len(entity.terms) > len(known.terms):
            # "coolant filter F-80" says more than "F-80".
            self._entities[entity.key] = entity
        entity = self._entities[entity.key]
        for section in named_in:
            self.mentions[(entity.key, section.id)] = Mention(entity, section.id)
        return entity

    def add_relation(self, proposal: ProposedRelation) -> None:
        if (proposal.source.type, proposal.target.type) != ENDPOINTS[proposal.relation]:
            self._reject(f"{proposal.relation} has the wrong start or end")
            return
        section = self._sections.get(proposal.section)
        if section is None or not _contains(section.text, proposal.quote):
            self._reject(f"{proposal.relation}: the quote is not in the document")
            return
        source = self._add_reference(proposal.source)
        target = self._add_reference(proposal.target)
        if source is None or target is None:
            return
        in_quote = [_is_named_in(entity, proposal.quote) for entity in (source, target)]
        if not any(in_quote):
            self._reject(f"{proposal.relation}: the quote names neither entity")
            return
        confidence = proposal.confidence
        if not all(in_quote):
            confidence = min(confidence, CONFIDENCE_WITH_ONE_ENTITY_IN_QUOTE)
        if confidence < self._min_confidence:
            self._reject(f"{proposal.relation}: confidence {confidence:.2f} is too low")
            return
        key = (source.key, proposal.relation, target.key, section.id)
        known = self.facts.get(key)
        if known is None or known.confidence < confidence:
            self.facts[key] = Fact(
                source, proposal.relation, target, section.id, proposal.quote, confidence
            )

    def _add_reference(self, reference: EntityReference) -> Entity | None:
        return self.add_entity(reference.type, reference.name)

    def _reject(self, reason: str) -> None:
        self._rejections.append(reason)


def _contains(text: str, quote: str) -> bool:
    """Ignore upper case and line breaks, but nothing else."""
    return " ".join(quote.split()).casefold() in " ".join(text.split()).casefold()


def _is_named_in(entity: Entity, text: str) -> bool:
    codes = find_codes(entity.key)
    if codes:
        # Compares whole codes: EL-1 is not named in a text about EL-11.
        return codes[0] in find_codes(text)
    return set(entity.terms) <= set(tokenize(text))
