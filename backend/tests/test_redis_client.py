"""Redis coordination must fail quickly instead of hanging user-facing requests."""

from __future__ import annotations

from typing import cast

import pytest
import redis.asyncio as aioredis

from app.core import redis_client
from app.core.config import Settings


async def test_redis_client_uses_bounded_connect_and_read_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class FakeRedis:
        async def ping(self) -> bool:
            return True

        async def aclose(self) -> None:
            return None

    fake = cast(aioredis.Redis, FakeRedis())

    def fake_from_url(url: str, **kwargs: object) -> aioredis.Redis:
        captured["url"] = url
        captured.update(kwargs)
        return fake

    monkeypatch.setattr(aioredis, "from_url", fake_from_url)
    settings = Settings(
        _env_file=None,
        rate_limit_backend="redis",
        redis_url="redis://cache.test:6379/0",
    )

    client = await redis_client.create_redis(settings)

    assert client is fake
    assert captured == {
        "url": "redis://cache.test:6379/0",
        "decode_responses": True,
        "socket_connect_timeout": redis_client.REDIS_CONNECT_TIMEOUT_SECONDS,
        "socket_timeout": redis_client.REDIS_SOCKET_TIMEOUT_SECONDS,
    }
