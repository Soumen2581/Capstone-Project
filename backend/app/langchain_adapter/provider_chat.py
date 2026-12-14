"""Chat model that delegates to the existing ``LLMProvider`` catalogue.

This keeps ranked routing / FakeProvider / cost accounting intact while letting
LangChain agents speak a ChatModel interface.
"""

from __future__ import annotations

from typing import Any

from app.providers.base import CompletionRequest, CompletionResponse, LLMProvider, ModelSpec
from app.schemas.execution import TokenUsage


async def provider_generate_async(
    provider: LLMProvider,
    model: ModelSpec,
    *,
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    max_output_tokens: int,
    response_schema: dict[str, object] | None = None,
    timeout_seconds: float = 120.0,
) -> CompletionResponse:
    request = CompletionRequest(
        model=model,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        response_schema=response_schema,
        timeout_seconds=timeout_seconds,
    )
    return await provider.generate(request)


def build_langchain_chat_model(
    provider: LLMProvider,
    model: ModelSpec,
    *,
    temperature: float = 0.2,
    max_tokens: int | None = None,
    response_schema: dict[str, object] | None = None,
    timeout_seconds: float = 120.0,
) -> Any:
    """Return a LangChain ``BaseChatModel`` backed by ``provider``, or raise ImportError."""
    from langchain_core.callbacks import CallbackManagerForLLMRun
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from pydantic import Field, PrivateAttr

    resolved_max_tokens = model.max_output_tokens if max_tokens is None else max_tokens
    provider_name = provider.name
    model_id = model.id

    class ProviderBackedChatModel(BaseChatModel):
        provider_name: str = Field(default="unknown")
        model_id: str = Field(default="unknown")
        temperature: float = Field(default=0.2)
        max_tokens: int = Field(default=4_096)
        _provider: LLMProvider = PrivateAttr()
        _model: ModelSpec = PrivateAttr()
        _response_schema: dict[str, object] | None = PrivateAttr(default=None)
        _timeout_seconds: float = PrivateAttr(default=120.0)

        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            object.__setattr__(self, "_provider", provider)
            object.__setattr__(self, "_model", model)
            object.__setattr__(self, "_response_schema", response_schema)
            object.__setattr__(self, "_timeout_seconds", timeout_seconds)

        @property
        def _llm_type(self) -> str:
            return f"agent-mesh-{provider.name}"

        def _messages_to_prompts(self, messages: list[BaseMessage]) -> tuple[str, str]:
            system = ""
            user_parts: list[str] = []
            for message in messages:
                content = _message_text(message)
                if isinstance(message, SystemMessage):
                    system = content
                elif isinstance(message, HumanMessage):
                    user_parts.append(content)
                elif isinstance(message, AIMessage):
                    user_parts.append(f"Assistant: {content}")
                else:
                    user_parts.append(content)
            return system or "You are a helpful assistant.", "\n\n".join(user_parts)

        def _completion_to_result(self, response: CompletionResponse) -> ChatResult:
            generation = ChatGeneration(
                message=AIMessage(
                    content=response.text,
                    response_metadata={
                        "provider": response.provider,
                        "model": response.model,
                        "usage": {
                            "input_tokens": response.usage.input_tokens,
                            "output_tokens": response.usage.output_tokens,
                        },
                        "finish_reason": response.finish_reason,
                    },
                )
            )
            return ChatResult(generations=[generation])

        def _generate(
            self,
            messages: list[BaseMessage],
            stop: list[str] | None = None,  # noqa: ARG002 — BaseChatModel signature
            run_manager: CallbackManagerForLLMRun | None = None,  # noqa: ARG002
            **kwargs: Any,
        ) -> ChatResult:
            import asyncio

            system, user = self._messages_to_prompts(messages)

            async def _run() -> CompletionResponse:
                return await provider_generate_async(
                    self._provider,
                    self._model,
                    system_prompt=system,
                    user_prompt=user,
                    temperature=float(kwargs.get("temperature", self.temperature)),
                    max_output_tokens=int(kwargs.get("max_tokens", self.max_tokens)),
                    response_schema=self._response_schema,
                    timeout_seconds=self._timeout_seconds,
                )

            try:
                asyncio.get_running_loop()
            except RuntimeError:
                response = asyncio.run(_run())
                return self._completion_to_result(response)
            raise RuntimeError(
                "ProviderBackedChatModel._generate cannot run inside an event loop; use ainvoke"
            )

        async def _agenerate(
            self,
            messages: list[BaseMessage],
            stop: list[str] | None = None,  # noqa: ARG002 — BaseChatModel signature
            run_manager: Any = None,  # noqa: ARG002
            **kwargs: Any,
        ) -> ChatResult:
            system, user = self._messages_to_prompts(messages)
            response = await provider_generate_async(
                self._provider,
                self._model,
                system_prompt=system,
                user_prompt=user,
                temperature=float(kwargs.get("temperature", self.temperature)),
                max_output_tokens=int(kwargs.get("max_tokens", self.max_tokens)),
                response_schema=self._response_schema,
                timeout_seconds=self._timeout_seconds,
            )
            return self._completion_to_result(response)

    return ProviderBackedChatModel(
        provider_name=provider_name,
        model_id=model_id,
        temperature=temperature,
        max_tokens=resolved_max_tokens,
    )


def usage_from_ai_message(message: Any) -> TokenUsage:
    meta = getattr(message, "response_metadata", None) or {}
    usage = meta.get("usage") or {}
    return TokenUsage(
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
    )


def _message_text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and "text" in block:
                parts.append(str(block["text"]))
        return "\n".join(parts)
    return str(content)
