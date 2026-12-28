"""Recognises when two spellings mean the same thing.

"machine EL-8", "EL-8" and "el-8" must become one node, otherwise the graph falls apart into
pieces that are not connected.
"""

from uuid import UUID

from app.graph.schema import Entity, EntityType
from app.retrieval.query_planning import IDENTIFIER
from app.retrieval.tokenizer import tokenize

# Codes that can only belong to one type of entity.
TYPE_OF_PREFIX = {
    "INC": EntityType.INCIDENT,
    "MR": EntityType.MAINTENANCE_RECORD,
}
# Without a number, "overheating" in two reports would wrongly become the same event.
EVENT_TYPES = (EntityType.INCIDENT, EntityType.MAINTENANCE_RECORD)
# Words that only repeat the type.
FILLER_WORDS = {"machine", "component", "incident", "technician", "plant", "report", "record"}
FILLER_TERMS = {term for word in FILLER_WORDS for term in tokenize(word)}


def find_codes(text: str) -> list[str]:
    """Return codes such as EL-8 in upper case, in order and without duplicates."""
    return list(dict.fromkeys(code.upper() for code in IDENTIFIER.findall(text)))


def create_entity(entity_type: EntityType, name: str, *, document_id: UUID) -> Entity | None:
    """Return None if the name does not identify anything of this type."""
    name = " ".join(name.split())
    codes = find_codes(name)
    code_words = {code.lower() for code in codes}
    terms = tuple(
        term for term in tokenize(name) if term not in code_words and term not in FILLER_TERMS
    )
    if codes:
        code = codes[0]
        expected_type = TYPE_OF_PREFIX.get(code.split("-")[0])
        if expected_type and expected_type is not entity_type:
            return None
        # "machine EL-9" says no more than "EL-9".
        return Entity(entity_type, code, name if terms else code, terms)
    if not terms:
        return None
    key = " ".join(terms)
    if entity_type in EVENT_TYPES:
        key = f"{document_id}/{key}"
    return Entity(entity_type, key, name, terms)
