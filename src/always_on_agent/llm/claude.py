"""Anthropic Claude provider. Model-agnostic boundary: Agent Loop only
depends on BaseLLM, so OpenAI/local providers can be added as new classes."""
from __future__ import annotations

from ..config import get_settings
from .base import BaseLLM, LLMResponse, ToolCall


class ClaudeLLM(BaseLLM):
    def __init__(self):
        try:
            import anthropic
        except ImportError as exc:
            raise RuntimeError("anthropic package not installed: pip install 'always-on-agent[anthropic]'") from exc
        settings = get_settings()
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY / AOA_ANTHROPIC_API_KEY is not set")
        self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self._model = settings.anthropic_model
        self._max_tokens = settings.llm_max_tokens

    def complete(self, *, system, messages, tools):
        api_messages = []
        for m in messages:
            if m.get("role") == "tool":
                api_messages.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": m.get("tool_call_id", "call-1"), "content": str(m.get("content", ""))}]})
            elif m.get("role") == "assistant_tool_call":
                api_messages.append({"role": "assistant", "content": [{"type": "tool_use", "id": c.get("id", "call-1"), "name": c.get("name", ""), "input": c.get("args", {})} for c in m.get("calls", [])]})
            else:
                api_messages.append({"role": m.get("role", "user"), "content": str(m.get("content", ""))})
        resp = self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=system,
            messages=api_messages or [{"role": "user", "content": "hello"}],
            tools=[{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools] or None,
        )
        text_parts, calls = [], []
        for block in resp.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                calls.append(ToolCall(name=block.name, args=dict(block.input or {}), id=block.id))
        return LLMResponse(text="\n".join(text_parts), tool_calls=calls)


def get_llm() -> BaseLLM:
    settings = get_settings()
    provider = settings.llm_provider
    if provider in ("ollama", "openai"):
        from .openai_compatible import OpenAICompatibleLLM

        return OpenAICompatibleLLM()
    if provider == "mock":
        from .mock import MockLLM

        return MockLLM()
    if provider == "claude" or (provider == "auto" and settings.anthropic_api_key):
        try:
            return ClaudeLLM()
        except RuntimeError:
            if provider == "claude":
                raise
    from .mock import MockLLM

    return MockLLM()
