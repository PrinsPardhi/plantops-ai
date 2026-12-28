"""Settings of the knowledge graph. Set them in .env as PLANTOPS_GRAPH__<NAME>."""

from pydantic import BaseModel, Field


class GraphSettings(BaseModel):
    # Switch off to run without Neo4j and to save the model calls during uploads.
    enabled: bool = True

    # Extraction. Text is sent to the model in parts of this many characters.
    extraction_batch_size: int = Field(8000, ge=1000, le=50_000)
    # Facts with a lower confidence are not saved.
    min_confidence: float = Field(0.6, ge=0, le=1)

    # Retrieval: how far to follow relations, and how many sections to return.
    max_hops: int = Field(3, ge=1, le=4)
    top_k: int = Field(10, ge=1, le=50)
    # If the question names nothing in the graph, start from this many text results that do.
    seed_sections: int = Field(3, ge=1, le=10)
    query_timeout_seconds: float = Field(5, gt=0, le=60)
