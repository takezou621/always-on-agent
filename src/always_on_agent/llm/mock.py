"""Deterministic mock LLM — lets the whole platform run/demo/test with no API key.

Behaviour (driven by the latest user message / event payload):
  - payload {"action":"remember","key":..,"value":..} -> calls `remember` tool
  - payload {"action":"followup_in_seconds":N, ...}   -> calls `set_followup_timer`
  - payload containing a tool result                  -> final text summarising it
  - otherwise                                         -> echoes a helpful reply
"""
from __future__ import annotations

import json

from .base import BaseLLM, LLMResponse, ToolCall


class MockLLM(BaseLLM):
    def complete(self, *, system, messages, tools):
        last = messages[-1] if messages else {}
        content = last.get("content", "")
        if last.get("role") == "tool":
            return LLMResponse(text=f"Done. Tool result: {content}")
        try:
            payload = json.loads(content) if content.strip().startswith("{") else {}
        except json.JSONDecodeError:
            payload = {}
        action = payload.get("action")
        tool_names = {t.name for t in tools}
        if action == "remember" and "remember" in tool_names:
            return LLMResponse(tool_calls=[ToolCall(name="remember", args={"key": payload.get("key", "note"), "value": payload.get("value", "")})])
        if action in ("followup", "followup_in_seconds") and "set_followup_timer" in tool_names:
            secs = int(payload.get("followup_in_seconds", payload.get("seconds", 60)))
            return LLMResponse(tool_calls=[ToolCall(name="set_followup_timer", args={"delay_seconds": secs, "message": payload.get("message", "follow up")})])
        if "current_time" in tool_names and ("time" in content.lower() and len(content) < 120 and action is None and payload.get("ask_time")):
            return LLMResponse(tool_calls=[ToolCall(name="current_time", args={})])
        text = payload.get("text") or payload.get("message") or content
        return LLMResponse(text=f"Received: {text}" if text else "Received an empty event.")
