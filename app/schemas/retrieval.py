"""Retrieved chunk and citation schemas shared by the API and the graph."""

from pydantic import BaseModel, Field


class RetrievedChunk(BaseModel):
    chunk_id: str
    document_id: str
    title: str
    content: str
    score: float
    rank: int | None = None
    source: str = "policy"
    section: str | None = None
    chunk_index: int = 0
    policy_version: str = "v1"
    metadata: dict[str, str] = Field(default_factory=dict)


class Citation(BaseModel):
    document_id: str
    title: str
    chunk_id: str
    section: str | None = None
