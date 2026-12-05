from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ToolCall:
    name: str
    args: dict = field(default_factory=dict)
    id: str = "call-1"


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict


class BaseLLM:
    def complete(self, *, system: str, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        raise NotImplementedError
