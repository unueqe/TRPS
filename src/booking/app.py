"""Application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import Depends, FastAPI
from redis.asyncio import Redis
from starlette.middleware.base import BaseHTTPMiddleware

from booking.adapters.db import create_pool
from booking.adapters.rabbitmq_publisher import RabbitMqEventBus
from booking.adapters.valkey_cache import ValkeyCache
from booking.api import bookings, catalog, payments, system
from booking.api.dependencies import authenticate_request
from booking.api.errors import install_error_handlers
from booking.api.headers import BookingAPI
from booking.api.middleware import request_context
from booking.api.rate_limit import LoginLimiter
from booking.config import Settings, get_settings
from booking.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.environment)

    # Broker and cache connect lazily; creating clients does not touch the network.
    app_event_bus = RabbitMqEventBus(str(settings.broker_url))
    app_redis = Redis.from_url(str(settings.cache_url))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.pool = await create_pool(settings)
        structlog.get_logger().info("database_pool_created", max_size=10)
        try:
            yield
        finally:
            await app_event_bus.close()
            await app_redis.aclose()
            await app.state.pool.close()
            structlog.get_logger().info("database_pool_closed")

    development = settings.environment == "development"
    app = BookingAPI(
        dependencies=[Depends(authenticate_request)],
        title="Booking API",
        version=settings.app_version,
        docs_url="/docs" if development else None,
        redoc_url="/redoc" if development else None,
        openapi_url="/openapi.json" if development else None,
        lifespan=lifespan,
    )
    app.cors_origins = tuple(settings.cors_allowed_origins)
    app.state.login_limiter = LoginLimiter()
    app.state.event_bus = app_event_bus
    app.state.redis = app_redis
    app.state.cache = ValkeyCache(app_redis)
    install_error_handlers(app)
    app.add_middleware(BaseHTTPMiddleware, dispatch=request_context)
    app.include_router(system.router)
    from booking.api import auth

    app.include_router(auth.router)
    app.include_router(bookings.router)
    app.include_router(catalog.router)
    app.include_router(payments.router)

    app.dependency_overrides.setdefault(get_settings, lambda: settings)

    structlog.get_logger().info(
        "service_started",
        version=settings.app_version,
        environment=settings.environment,
        port=settings.port,
    )
    return app
