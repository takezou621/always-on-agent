"""OpenAI-compatible provider — Ollama, LM Studio, vLLM, OpenAI, etc.

Verified target: Ollama on a LAN host (e.g. GMKtec EVO X2 running
gpt-oss:120b) at http://<host>:11434/v1. Local large models can take
~1 minute to (re)load after idle, so the timeout is generous and
configurable (AOA_LLM_TIMEOUT_SECONDS).
"""
from __future__ import annotations

import json

import httpx

from ..config import get_settings
from .base import BaseLLM, LLMResponse, ToolCall


class OpenAICompatibleLLM(BaseLLM):
    def __init__(self, *, base_url: str | None = None, model: str | None = None, api_key: str | None = None, timeout: float | None = None):
        settings = get_settings()
        self._base = (base_url or settings.openai_base_url).rstrip("/")
        self._model = model or settings.openai_model
        self._key = api_key if api_key is not None else settings.openai_api_key
        self._timeout = timeout if timeout is not None else settings.llm_timeout_seconds
        self._max_tokens = settings.llm_max_tokens

    def complete(self, *, system, messages, tools):
        api_messages: list[dict] = [{"role": "system", "content": system}]
        for m in messages:
            role = m.get("role", "user")
            if role == "tool":
                api_messages.append({"role": "tool", "tool_call_id": m.get("tool_call_id", "call-1"), "content": str(m.get("content", ""))})
            elif role == "assistant_tool_call":
                tcs = [
                    {"id": c.get("id", "call-1"), "type": "function", "function": {"name": c.get("name", ""), "arguments": json.dumps(c.get("args", {}))}}
                    for c in m.get("calls", [])
                ]
                api_messages.append({"role": "assistant", "content": None, "tool_calls": tcs})
            else:
                api_messages.append({"role": role, "content": str(m.get("content", ""))})
        body: dict = {"model": self._model, "messages": api_messages, "max_tokens": self._max_tokens}
        if tools:
            body["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
                for t in tools
            ]
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        resp = httpx.post(f"{self._base}/chat/completions", json=body, headers=headers, timeout=self._timeout)
        resp.raise_for_status()
        data = resp.json()
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        calls: list[ToolCall] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except json.JSONDecodeError:
                args = {}
            calls.append(ToolCall(name=fn.get("name", ""), args=args, id=tc.get("id", "call-1")))
        return LLMResponse(text=(msg.get("content") or "").strip(), tool_calls=calls)
