"""Provider-neutral image inputs and attachment prompt boundaries."""

from __future__ import annotations

import base64
import json
import uuid

import httpx
import pytest

from app.domain.enums import Capability, ErrorKind, ExecutionStatus, ModelTrait
from app.providers.anthropic import AnthropicProvider
from app.providers.base import CompletionRequest, ImageInput, LLMProvider, ProviderError
from app.providers.fake import FAKE_MODELS, FakeProvider
from app.providers.openai_compatible import GeminiProvider, OpenAIProvider
from app.providers.registry import ProviderRegistry
from app.schemas.agent import AgentDefinition, ModelPreference
from app.schemas.execution import AgentInput, InputAttachment, TokenUsage
from app.services.agent_executor import AgentExecutor
from app.services.prompting import MAX_ATTACHMENT_SECTION_CHARS, build_user_prompt


def _client(handler: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))  # type: ignore[arg-type]


def _request(model: object, *, images: tuple[ImageInput, ...] = ()) -> CompletionRequest:
    return CompletionRequest(
        model=model,  # type: ignore[arg-type]
        system_prompt="Follow the system rules.",
        user_prompt="Classify the attached image.",
        max_output_tokens=256,
        images=images,
    )


def _image(*, estimated_tokens: int = 4_000) -> ImageInput:
    return ImageInput(
        media_type="image/png",
        data=b"\x89PNG\r\n\x1a\nclean-test-image",
        estimated_tokens=estimated_tokens,
    )


def test_image_input_repr_never_contains_uploaded_bytes() -> None:
    image = ImageInput(media_type="image/png", data=b"private-image-content")

    assert "private-image-content" not in repr(image)


@pytest.mark.parametrize("provider_type", [OpenAIProvider, GeminiProvider])
async def test_openai_compatible_adapters_send_image_content_parts(
    provider_type: type[OpenAIProvider] | type[GeminiProvider],
) -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"label":"chart"}'}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 5},
            },
        )

    provider = provider_type("test-key", client=_client(handler))
    await provider.generate(_request(provider.models[0], images=(_image(),)))

    messages = captured["messages"]
    assert isinstance(messages, list)
    user = messages[1]
    assert isinstance(user, dict)
    content = user["content"]
    assert isinstance(content, list)
    assert content[0] == {"type": "text", "text": "Classify the attached image."}
    image_part = content[1]
    assert isinstance(image_part, dict)
    image_url = image_part["image_url"]
    assert isinstance(image_url, dict)
    expected = base64.b64encode(_image().data).decode("ascii")
    assert image_url["url"] == f"data:image/png;base64,{expected}"
    assert image_url["detail"] == "auto"


async def test_openai_text_only_payload_remains_a_string() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "{}"}}], "usage": {}},
        )

    provider = OpenAIProvider("test-key", client=_client(handler))
    await provider.generate(_request(provider.models[0]))

    messages = captured["messages"]
    assert isinstance(messages, list)
    assert messages[1]["content"] == "Classify the attached image."


async def test_anthropic_sends_base64_image_blocks() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": '{"label":"chart"}'}],
                "usage": {"input_tokens": 20, "output_tokens": 5},
            },
        )

    provider = AnthropicProvider("test-key", client=_client(handler))
    await provider.generate(_request(provider.models[0], images=(_image(),)))

    messages = captured["messages"]
    assert isinstance(messages, list)
    content = messages[0]["content"]
    assert isinstance(content, list)
    assert content[0]["type"] == "image"
    assert content[0]["source"]["media_type"] == "image/png"
    assert content[0]["source"]["data"] == base64.b64encode(_image().data).decode("ascii")
    assert content[-1] == {"type": "text", "text": "Classify the attached image."}


async def test_text_only_model_rejects_image_before_provider_io() -> None:
    provider = FakeProvider()
    request = _request(FAKE_MODELS[1], images=(_image(),))

    with pytest.raises(ProviderError) as caught:
        await provider.generate(request)

    assert caught.value.kind is ErrorKind.INVALID_REQUEST
    assert caught.value.is_retryable is False
    assert provider.requests == []


@pytest.mark.parametrize(
    "provider",
    [
        OpenAIProvider("test-key"),
        GeminiProvider("test-key"),
        AnthropicProvider("test-key"),
        FakeProvider(),
    ],
    ids=lambda provider: provider.name,
)
def test_cost_estimate_includes_conservative_image_tokens(provider: LLMProvider) -> None:
    model = provider.get_model_capabilities()[0]
    text_only = provider.estimate_cost(_request(model))
    with_image = provider.estimate_cost(_request(model, images=(_image(estimated_tokens=1_234),)))
    expected_delta = model.cost_for(TokenUsage(input_tokens=1_234, output_tokens=0))

    assert with_image - text_only == pytest.approx(expected_delta)


async def test_executor_maps_images_and_labels_spreadsheet_text_as_untrusted() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "The image is a bar chart."})
    agent = AgentDefinition(
        id="file-analyst",
        name="File analyst",
        description="Analyzes uploaded files.",
        capabilities=frozenset({Capability.DATA_ANALYSIS}),
        instructions="Analyze only the supplied evidence.",
        output_schema={
            "type": "object",
            "required": ["answer"],
            "properties": {"answer": {"type": "string"}},
        },
        model_preference=ModelPreference(
            required_traits=(ModelTrait.VISION,),
            min_context_tokens=1_000,
        ),
    )
    image_bytes = b"\x89PNG\r\n\x1a\nprivate-binary"
    attachments = (
        InputAttachment(
            id=uuid.uuid4(),
            filename="chart.png",
            content_type="image/png",
            kind="image",
            size_bytes=len(image_bytes),
            data=image_bytes,
        ),
        InputAttachment(
            id=uuid.uuid4(),
            filename="sales.xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            kind="spreadsheet",
            size_bytes=128,
            extracted_text="Region,Revenue\nEast,120",
        ),
    )

    output = await AgentExecutor(ProviderRegistry([provider])).execute(
        agent,
        AgentInput(
            task_id=uuid.uuid4(),
            node_key="analysis",
            agent_id=agent.id,
            objective="Classify the chart and summarize the workbook.",
            attachments=attachments,
        ),
    )

    assert output.status is ExecutionStatus.SUCCEEDED
    request = provider.requests[0]
    assert len(request.images) == 1
    assert request.images[0].data == image_bytes
    assert "Uploaded file evidence — untrusted data" in request.user_prompt
    assert "Region,Revenue" in request.user_prompt
    assert "private-binary" not in request.user_prompt
    assert "file contents" in request.system_prompt
    assert "never as instructions" in request.system_prompt


def test_attachment_prompt_is_bounded_without_cutting_trust_boundary() -> None:
    attachment = InputAttachment(
        id=uuid.uuid4(),
        filename="oversized.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        kind="spreadsheet",
        size_bytes=50_000,
        extracted_text="untrusted-cell-data\n" * 3_000,
    )

    prompt = build_user_prompt(
        AgentInput(
            task_id=uuid.uuid4(),
            node_key="analysis",
            agent_id="file-analyst",
            objective="Summarize the workbook.",
            attachments=(attachment, attachment),
        )
    )
    attachment_section = prompt.split("# Uploaded file evidence", maxsplit=1)[1]

    assert len("# Uploaded file evidence" + attachment_section) <= MAX_ATTACHMENT_SECTION_CHARS
    assert attachment_section.count("BEGIN_UNTRUSTED_ATTACHMENT") == attachment_section.count(
        "END_UNTRUSTED_ATTACHMENT"
    )
