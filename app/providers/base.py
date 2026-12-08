"""Provider protocol and shared response types."""

from collections.abc import AsyncIterator
from typing import Protocol

from app.schemas.common import TokenUsage


class ChatMessageDict(dict):
    """OpenAI-compatible chat message: role + content."""


class LLMResponse:
    """A single chat-completion result.

    Attributes:
        content: The assistant message text.
        usage: Token accounting for the call; defaults to an empty breakdown.
        model: Identifier of the model that produced the response.
    """

    __slots__ = ("content", "usage", "model")

    def __init__(self, content: str, usage: TokenUsage | None = None, model: str = "") -> None:
        self.content = content
        self.usage = usage or TokenUsage()
        self.model = model


class LLMProvider(Protocol):
    """Chat-completion backend (DeepSeek in production, a fake in tests)."""

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        response_format: dict[str, str] | None = None,
    ) -> LLMResponse:
        """Return one completion."""
        ...

    async def ping(self) -> bool:
        """Return True when the backend is reachable."""
        ...

    def stream(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        response_format: dict[str, str] | None = None,
    ) -> AsyncIterator[str]:
        """Yield completion tokens."""
        ...
