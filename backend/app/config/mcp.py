"""Settings of the MCP servers and of our client. Set them in .env as PLANTOPS_MCP__<NAME>."""

from pydantic import BaseModel, Field


class McpSettings(BaseModel):
    enabled: bool = True
    # Where the agents reach the servers. By default they are part of this application.
    url: str = "http://127.0.0.1:8000/mcp"
    # Host names under which clients may call the servers. Protects against DNS rebinding.
    allowed_hosts: list[str] = ["127.0.0.1:*", "localhost:*"]
    # A server that does not answer must not delay every question for long.
    discovery_timeout_seconds: float = Field(5, gt=0, le=60)
    call_timeout_seconds: float = Field(30, gt=0, le=300)
