"""Dense and sparse search with a real, in-memory Qdrant."""

from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from qdrant_client import AsyncQdrantClient

from app.retrieval.dense import DenseRetriever
from app.retrieval.search_index import SearchIndex
from app.retrieval.sparse import SparseRetriever
from app.retrieval.types import ChunkRecord, Retriever, ScoreType, SearchFilter
from tests.fakes import FakeEmbeddings

pytestmark = pytest.mark.anyio

PLANT_A = SearchFilter(tenant_id="plant-a")


def make_record(
    text: str, *, tenant: str = "plant-a", document_id: UUID | None = None, file_type: str = "txt"
) -> ChunkRecord:
    return ChunkRecord(
        id=uuid4(),
        tenant_id=tenant,
        document_id=document_id or uuid4(),
        parent_id=uuid4(),
        file_name="note.txt",
        file_type=file_type,
        chunk_index=0,
        location=None,
        text=text,
        context="",
    )


class Indexes:
    def __init__(self) -> None:
        self.client = AsyncQdrantClient(":memory:")
        self.dense = DenseRetriever(
            self.client,
            FakeEmbeddings(),
            collection_prefix="test",
            embedding_model="fake/model",
            score_threshold=0.1,
        )
        self.sparse = SparseRetriever(
            self.client, collection_prefix="test", k1=1.2, b=0.75, average_length=10
        )
        self.both = SearchIndex(dense=self.dense, sparse=self.sparse)
        self.retrievers: list[Retriever] = [self.dense, self.sparse]


@pytest.fixture
async def indexes() -> AsyncIterator[Indexes]:
    created = Indexes()
    yield created
    await created.client.close()


async def test_best_match_comes_first_and_the_record_survives(indexes: Indexes) -> None:
    pump = make_record("coolant pump inspection finished")
    await indexes.both.add([make_record("conveyor belt inspection finished"), pump])

    for retriever in indexes.retrievers:
        results = await retriever.retrieve("coolant pump inspection", limit=5, filters=PLANT_A)
        assert results[0].record == pump
        assert len(results) == 2
        assert results[0].final_score_type is ScoreType(retriever.name)
        assert results[0].final_score > results[1].final_score > 0


async def test_limit_is_respected(indexes: Indexes) -> None:
    await indexes.both.add([make_record(f"coolant pump number {n}") for n in range(5)])

    for retriever in indexes.retrievers:
        assert len(await retriever.retrieve("coolant pump", limit=2, filters=PLANT_A)) == 2


async def test_other_tenants_are_never_found(indexes: Indexes) -> None:
    secret = make_record("coolant pump secret", tenant="plant-b")
    await indexes.both.add([secret])

    for retriever in indexes.retrievers:
        assert await retriever.retrieve("coolant pump", limit=5, filters=PLANT_A) == []
        # Knowing the ID of a foreign document does not help either.
        filters = SearchFilter(tenant_id="plant-a", document_ids=[secret.document_id])
        assert await retriever.retrieve("coolant pump", limit=5, filters=filters) == []


async def test_metadata_filters(indexes: Indexes) -> None:
    text, pdf = make_record("coolant pump"), make_record("coolant pump", file_type="pdf")
    await indexes.both.add([text, pdf])

    for retriever in indexes.retrievers:
        by_type = SearchFilter(tenant_id="plant-a", file_types=["pdf"])
        by_document = SearchFilter(tenant_id="plant-a", document_ids=[text.document_id])
        found = await retriever.retrieve("coolant pump", limit=5, filters=by_type)
        assert [chunk.record for chunk in found] == [pdf]
        found = await retriever.retrieve("coolant pump", limit=5, filters=by_document)
        assert [chunk.record for chunk in found] == [text]


async def test_deletion_reaches_both_indexes_but_not_other_tenants(indexes: Indexes) -> None:
    record = make_record("coolant pump")
    await indexes.both.add([record, make_record("coolant valve")])

    await indexes.both.delete_document("plant-b", record.document_id)
    for retriever in indexes.retrievers:
        assert len(await retriever.retrieve("coolant", limit=5, filters=PLANT_A)) == 2

    await indexes.both.delete_document("plant-a", record.document_id)
    for retriever in indexes.retrievers:
        found = await retriever.retrieve("coolant", limit=5, filters=PLANT_A)
        assert [chunk.record.text for chunk in found] == ["coolant valve"]


async def test_indexing_again_updates_a_chunk(indexes: Indexes) -> None:
    record = make_record("coolant pump")
    changed = ChunkRecord(**{**record.__dict__, "text": "hydraulic valve"})
    await indexes.both.add([record])
    await indexes.both.add([changed])

    for retriever in indexes.retrievers:
        assert await retriever.retrieve("coolant pump", limit=5, filters=PLANT_A) == []
        found = await retriever.retrieve("hydraulic valve", limit=5, filters=PLANT_A)
        assert [chunk.record for chunk in found] == [changed]


async def test_bm25_prefers_rare_words_and_short_texts(indexes: Indexes) -> None:
    rare = make_record("machine EL-8")
    long = make_record("machine EL-8 " + "with many other unrelated details " * 5)
    common = [make_record(f"machine EL-{n}") for n in range(20, 30)]
    await indexes.both.add([*common, long, rare])

    found = await indexes.sparse.retrieve("machine EL-8", limit=3, filters=PLANT_A)

    assert [chunk.record for chunk in found[:2]] == [rare, long]


async def test_search_before_the_first_upload(indexes: Indexes) -> None:
    for retriever in indexes.retrievers:
        assert await retriever.retrieve("coolant", limit=5, filters=PLANT_A) == []
    assert await indexes.sparse.retrieve("what is it?", limit=5, filters=PLANT_A) == []
