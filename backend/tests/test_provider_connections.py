"""Provider connection encryption and Settings management APIs."""

from __future__ import annotations

from typing import cast

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.domain.enums import ProviderConnectionStatus
from app.models.provider import ProviderConnectionRecord
from app.services import provider_connections as connections
from app.services import provider_management as management


class _ScalarRows:
    def __init__(self, rows: list[ProviderConnectionRecord]) -> None:
        self._rows = rows

    def all(self) -> list[ProviderConnectionRecord]:
        return self._rows


class _ExecuteResult:
    def __init__(self, rows: list[ProviderConnectionRecord]) -> None:
        self._rows = rows

    def scalars(self) -> _ScalarRows:
        return _ScalarRows(self._rows)


class _ConnectionSession:
    def __init__(self, rows: list[ProviderConnectionRecord]) -> None:
        self._rows = rows

    async def execute(self, _statement: object) -> _ExecuteResult:
        return _ExecuteResult(self._rows)


def _session_with_connection(settings: Settings, status: ProviderConnectionStatus) -> AsyncSession:
    row = ProviderConnectionRecord(
        provider_id="openai",
        encrypted_api_key=connections.encrypt_secret(settings, "sk-test-provider-secret"),
        status=status.value,
        discovered_models=["gpt-4o"],
    )
    return cast(AsyncSession, _ConnectionSession([row]))


def test_mask_api_key_hides_the_secret() -> None:
    assert connections.mask_api_key("sk-abcdefghijklmnop") == "••••mnop"
    assert "sk-" not in connections.mask_api_key("sk-abcdefghijklmnop")


def test_encrypt_round_trip(settings: Settings) -> None:
    token = connections.encrypt_secret(settings, "sk-test-secret-value")
    assert "sk-test" not in token
    assert connections.decrypt_secret(settings, token) == "sk-test-secret-value"


async def test_list_providers_includes_disconnected_catalogue(
    db_client: AsyncClient,
) -> None:
    response = await db_client.get("/api/v1/providers")
    assert response.status_code == 200
    body = response.json()
    names = {item["name"] for item in body}
    assert {
        "openai",
        "anthropic",
        "google",
        "moonshot",
        "groq",
        "deepseek",
        "xai",
        "mistral",
        "cohere",
        "perplexity",
        "together",
        "qwen",
        "openrouter",
        "huggingface",
    } <= names
    openai = next(item for item in body if item["name"] == "openai")
    assert openai["configured"] is False
    assert openai["connection_status"] == "disconnected"
    assert openai["auth_method"] == "api_key"
    assert "api_key" not in str(body).lower() or all(
        "sk-" not in str(item.get("key_hint") or "") for item in body
    )


async def test_connect_requires_successful_auth(
    db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(
        _provider_id: str, _api_key: str
    ) -> tuple[ProviderConnectionStatus, list[str], str | None]:
        return ProviderConnectionStatus.AUTH_FAILED, [], "invalid api key sk-leak"

    monkeypatch.setattr(management, "test_provider_key", fail)
    response = await db_client.post(
        "/api/v1/providers/openai/connect",
        json={"api_key": "sk-definitely-fake-key"},
    )
    assert response.status_code == 400
    assert "sk-leak" not in response.text
    assert "sk-definitely" not in response.text


async def test_connect_persists_masked_credential(
    db_client: AsyncClient,
    seeded_session: AsyncSession,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def ok(
        _provider_id: str, _api_key: str
    ) -> tuple[ProviderConnectionStatus, list[str], str | None]:
        return ProviderConnectionStatus.CONNECTED, ["gpt-4o", "gpt-4o-mini"], None

    monkeypatch.setattr(management, "test_provider_key", ok)
    response = await db_client.post(
        "/api/v1/providers/openai/connect",
        json={"api_key": "sk-test-openai-secret-9999"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["provider"]["configured"] is True
    assert body["provider"]["key_hint"] == "••••9999"
    assert "sk-test-openai-secret" not in response.text
    assert "gpt-4o" in body["provider"]["discovered_models"]

    row = await connections.get_connection(seeded_session, "openai")
    assert row is not None
    assert connections.decrypt_secret(settings, row.encrypted_api_key).endswith("9999")


@pytest.mark.parametrize(
    "connection_status",
    [
        ProviderConnectionStatus.AUTH_FAILED,
        ProviderConnectionStatus.UNAVAILABLE,
        ProviderConnectionStatus.NO_MODELS,
        ProviderConnectionStatus.DISCONNECTED,
    ],
)
async def test_unhealthy_connections_are_excluded_from_live_registry_inputs(
    settings: Settings,
    connection_status: ProviderConnectionStatus,
) -> None:
    session = _session_with_connection(settings, connection_status)

    assert "openai" not in await connections.load_connection_secrets(session, settings)
    assert "openai" not in await connections.load_discovered_models(session)


async def test_connected_connection_is_included_in_live_registry_inputs(
    settings: Settings,
) -> None:
    session = _session_with_connection(
        settings,
        ProviderConnectionStatus.CONNECTED,
    )

    assert await connections.load_connection_secrets(session, settings) == {
        "openai": "sk-test-provider-secret"
    }
    assert await connections.load_discovered_models(session) == {"openai": ["gpt-4o"]}


async def test_disconnect_removes_settings_credential(
    db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def ok(
        _provider_id: str, _api_key: str
    ) -> tuple[ProviderConnectionStatus, list[str], str | None]:
        return ProviderConnectionStatus.CONNECTED, ["gpt-4o"], None

    monkeypatch.setattr(management, "test_provider_key", ok)
    await db_client.post(
        "/api/v1/providers/anthropic/connect",
        json={"api_key": "sk-ant-test-key-1234"},
    )
    response = await db_client.delete("/api/v1/providers/anthropic/disconnect")
    assert response.status_code == 200
    assert response.json()["provider"]["connection_status"] == "disconnected"
