"""Dependency-injection container and runtime composition."""

from __future__ import annotations

import logging

from app.config.settings import Settings
from app.infra.rate_limit import InMemoryRateLimiter, RedisRateLimiter
from app.infra.redis_client import connect_redis
from app.mcp.client import MCPClient, MCPClientConnectError, default_server_configs
from app.mcp.tools import build_adapters
from app.providers.base import LLMProvider
from app.providers.deepseek import DeepSeekProvider
from app.providers.fake import OfflineLLMProvider
from app.repositories.db import create_engine, create_session_factory, init_schema
from app.services.chat_service import ChatService
from app.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class AppContainer:
    def __init__(
        self,
        settings: Settings,
        llm: LLMProvider,
        chat_service: ChatService,
        engine,
        session_factory,
        redis=None,
        mcp_clients: list[MCPClient] | None = None,
    ) -> None:
        self.settings = settings
        self.llm = llm
        self.chat_service = chat_service
        self.engine = engine
        self.session_factory = session_factory
        self.redis = redis
        self.mcp_clients: list[MCPClient] = list(mcp_clients or [])

    async def aclose(self) -> None:
        for client in self.mcp_clients:
            try:
                await client.aclose()
            except BaseException:  # noqa: BLE001 - shutdown must not raise
                logger.warning("mcp_client_close_failed server=%s", client.config.name)
        self.mcp_clients = []
        closer = getattr(self.llm, "aclose", None)
        if closer:
            await closer()
        if self.redis is not None:
            closer = getattr(self.redis, "aclose", None)
            if closer:
                await closer()
        await self.engine.dispose()


async def build_infrastructure(settings: Settings):
    """Create the database session factory and optional Redis connection."""
    engine = create_engine(settings)
    await init_schema(engine)
    session_factory = create_session_factory(engine)
    redis = await connect_redis(settings)
    return engine, session_factory, redis


async def _register_mcp_tools(registry: ToolRegistry) -> list[MCPClient]:
    """Connect the MCP servers and register their tools; degrade on failure.

    A broken MCP server must never stop the API from booting: it is logged and
    simply leaves its tools unregistered (health/capabilities report the loss).
    """
    clients: list[MCPClient] = []
    for config in default_server_configs():
        try:
            client = await MCPClient(config).__aenter__()
        except MCPClientConnectError as exc:
            logger.warning("mcp_server_unavailable server=%s error=%s", config.name, exc)
            continue
        adapters = build_adapters(client)
        if not adapters:
            logger.warning("mcp_server_no_usable_tools server=%s", config.name)
            await client.aclose()
            continue
        for adapter in adapters:
            registry.register(adapter)
        clients.append(client)
        logger.info(
            "mcp_server_registered server=%s tools=%s",
            config.name,
            [adapter.name for adapter in adapters],
        )
    return clients


async def build_container(settings: Settings, seed: bool = False) -> AppContainer:
    """Compose runtime services from independently testable infrastructure builders."""
    llm: LLMProvider = (
        DeepSeekProvider(settings) if settings.llm_configured else OfflineLLMProvider()
    )
    engine, session_factory, redis = await build_infrastructure(settings)
    rate_limiter = (
        RedisRateLimiter(redis, limit=settings.rate_limit_per_minute)
        if redis is not None
        else InMemoryRateLimiter(limit=settings.rate_limit_per_minute)
    )
    registry = ToolRegistry()
    mcp_clients = await _register_mcp_tools(registry) if settings.mcp_enabled else []
    chat_service = ChatService(
        settings=settings,
        llm=llm,
        session_factory=session_factory,
        rate_limiter=rate_limiter,
        registry=registry,
    )
    logger.info(
        "runtime_ready database=%s cache=%s llm=%s mcp_tools=%s",
        "sqlite" if settings.use_sqlite else "postgresql",
        "redis" if redis is not None else "memory",
        "deepseek" if settings.llm_configured else "offline",
        registry.names(),
    )
    return AppContainer(
        settings=settings,
        llm=llm,
        chat_service=chat_service,
        engine=engine,
        session_factory=session_factory,
        redis=redis,
        mcp_clients=mcp_clients,
    )
