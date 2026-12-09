"""OpenAI Chat Completions adapter (function calling)."""

from __future__ import annotations

import json
import os
import time
from typing import Any

from ..tools import ToolSpec
from .base import ToolCall, Turn, Usage

DEFAULT_MODEL = "gpt-5"  # override with --model or APPROVER_OPENAI_MODEL


class OpenAIProvider:
    name = "openai"

    def __init__(self, model: str | None = None, effort: str | None = None, client: Any = None) -> None:
        self.model = model or os.environ.get("APPROVER_OPENAI_MODEL", DEFAULT_MODEL)
        self.effort = effort
        if client is None:
            import openai

            client = openai.OpenAI()
        self.client = client

    @staticmethod
    def convert_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
        return [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                  "parameters": t.parameters, "strict": True}} for t in tools]

    @staticmethod
    def convert_messages(system: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            elif m["role"] == "assistant":
                msg: dict[str, Any] = {"role": "assistant", "content": m.get("text") or None}
                if m.get("tool_calls"):
                    msg["tool_calls"] = [{"id": c["id"], "type": "function",
                                          "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}}
                                         for c in m["tool_calls"]]
                out.append(msg)
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        return out

    @staticmethod
    def parse(resp: Any, latency_ms: float, model: str) -> Turn:
        choice = resp.choices[0]
        msg = choice.message
        calls = []
        for c in msg.tool_calls or []:
            try:
                args = json.loads(c.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {"_unparseable": c.function.arguments}  # tool layer will reject it
            calls.append(ToolCall(id=c.id, name=c.function.name, arguments=args))
        u = resp.usage
        usage = Usage(getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0)
        return Turn(text=msg.content or "", tool_calls=calls, usage=usage, latency_ms=latency_ms,
                    stop_reason=str(choice.finish_reason), model=getattr(resp, "model", model) or model, raw=None)

    def complete(self, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec]) -> Turn:
        kwargs: dict[str, Any] = {}
        if self.effort:
            kwargs["reasoning_effort"] = self.effort
        t0 = time.perf_counter()
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=self.convert_messages(system, messages),
            tools=self.convert_tools(tools),
            tool_choice="auto",
            **kwargs,
        )
        return self.parse(resp, (time.perf_counter() - t0) * 1000, self.model)
