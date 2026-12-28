"""Document MCP server: search and read the documents of the plant."""

from typing import Annotated
from uuid import UUID

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from app.mcp.schemas import DocumentText, Passage, Passages, ResultLimit, SearchText
from app.mcp.services import ToolServices
from app.schemas.document import DocumentResponse
from app.schemas.search import SearchHit, SearchRequest


def to_passages(hits: list[SearchHit]) -> Passages:
    return Passages(
        passages=[
            Passage(
                document_id=hit.document_id,
                file_name=hit.file_name,
                location=hit.location,
                position=hit.chunk_index,
                text=hit.parent_text or hit.text,
            )
            for hit in hits
        ]
    )


def register_tools(server: MCPServer, services: ToolServices) -> None:
    @server.tool()
    async def search_documents(query: SearchText, limit: ResultLimit = 5) -> Passages:
        """Search manuals, procedures and reports. Returns the best matching passages."""
        async with services.open() as tenant:
            result = await tenant.rag.search(SearchRequest(question=query, top_k=limit))
            return to_passages(result.results)

    @server.tool()
    async def get_document(
        document_id: UUID,
        offset: Annotated[int, Field(ge=0, description="Passages to skip")] = 0,
        limit: ResultLimit = 10,
    ) -> DocumentText:
        """Read the text of one document, passage by passage."""
        async with services.open() as tenant:
            document, sections = await tenant.documents.read(document_id)
            return DocumentText(
                document_id=document.id,
                file_name=document.file_name,
                total_passages=len(sections),
                passages=[
                    Passage(
                        document_id=document.id,
                        file_name=document.file_name,
                        location=section.location,
                        position=section.section_index,
                        text=section.text,
                    )
                    for section in sections[offset : offset + limit]
                ],
            )

    @server.tool()
    async def get_document_metadata(document_id: UUID) -> DocumentResponse:
        """Get the name, type, size and processing status of one document."""
        async with services.open() as tenant:
            return DocumentResponse.model_validate(await tenant.documents.get(document_id))
