"""Domain-neutral retrieval kernel for the urban-policy MCP server.

Nothing in this package may import ``app`` or ``mcp_servers``. It contains pure
functions and small in-memory indexes so the server stays independent of the
legacy e-commerce retrieval code (roadmap TM-1).
"""

from mosaa_core.chunking import MAX_CHUNK_CHARS, OVERLAP_CHARS, chunk_policy, split_sections
from mosaa_core.fusion import reciprocal_rank_fusion
from mosaa_core.index import IndexStats, PolicyCorpusUnavailable, PolicyIndex
from mosaa_core.policy import PolicyChunk, PolicyMeta, parse_front_matter, parse_policy_file
from mosaa_core.search import PolicySearcher, SearchResult
from mosaa_core.tokenize import tokenize, tokenizer_name

__all__ = [
    "MAX_CHUNK_CHARS",
    "OVERLAP_CHARS",
    "chunk_policy",
    "split_sections",
    "reciprocal_rank_fusion",
    "IndexStats",
    "PolicyCorpusUnavailable",
    "PolicyIndex",
    "PolicyChunk",
    "PolicyMeta",
    "parse_front_matter",
    "parse_policy_file",
    "PolicySearcher",
    "SearchResult",
    "tokenize",
    "tokenizer_name",
]
