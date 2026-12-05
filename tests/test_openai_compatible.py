import json

import always_on_agent.llm.openai_compatible as oc
from always_on_agent.llm.base import ToolSpec


class FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def test_openai_compatible_tool_call_parsing(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["url"] = url
        captured["body"] = json
        return FakeResp({"choices": [{"message": {"content": "", "tool_calls": [
            {"id": "call_9", "type": "function", "function": {"name": "remember", "arguments": "{\"key\": \"fav\", \"value\": \"coffee\"}"}}
        ]}}]})

    monkeypatch.setattr(oc.httpx, "post", fake_post)
    llm = oc.OpenAICompatibleLLM(base_url="http://evo:11434/v1", model="gpt-oss:120b", api_key="ollama")
    resp = llm.complete(system="sys", messages=[{"role": "user", "content": "remember coffee"}],
                        tools=[ToolSpec(name="remember", description="save", input_schema={"type": "object", "properties": {}})])
    assert captured["url"] == "http://evo:11434/v1/chat/completions"
    assert captured["body"]["tools"][0]["function"]["name"] == "remember"
    assert resp.tool_calls[0].name == "remember"
    assert resp.tool_calls[0].args == {"key": "fav", "value": "coffee"}


def test_openai_compatible_text_and_tool_history(monkeypatch):
    def fake_post(url, json=None, headers=None, timeout=None):
        # second turn must carry assistant tool_call + tool result in OpenAI shape
        roles = [m["role"] for m in json["messages"]]
        assert "tool" in roles and "assistant" in roles
        return FakeResp({"choices": [{"message": {"content": "saved it"}}]})

    monkeypatch.setattr(oc.httpx, "post", fake_post)
    llm = oc.OpenAICompatibleLLM(base_url="http://evo:11434/v1", model="gpt-oss:120b")
    resp = llm.complete(system="sys", messages=[
        {"role": "user", "content": "hi"},
        {"role": "assistant_tool_call", "calls": [{"id": "c1", "name": "remember", "args": {"key": "k", "value": "v"}}]},
        {"role": "tool", "content": "remembered k=v", "tool_call_id": "c1"},
    ], tools=[])
    assert resp.text == "saved it"
    assert resp.tool_calls == []
