"""Anthropic Messages API adapter (manual tool loop, so the gate stays in our code)."""

from __future__ import annotations

import os
import time
from typing import Any

from ..tools import ToolSpec
from .base import ToolCall, Turn, Usage

DEFAULT_MODEL = "claude-opus-5-5"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str | None = None, effort: str | None = None, client: Any = None) -> None:
        self.model = model or os.environ.get("APPROVER_ANTHROPIC_MODEL", DEFAULT_MODEL)
        self.effort = effort or os.environ.get("APPROVER_ANTHROPIC_EFFORT", "medium")
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client = client

    @staticmethod
    def convert_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
        return [{"name": t.name, "description": t.description, "input_schema": t.parameters, "strict": True}
                for t in tools]

    @staticmethod
    def convert_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            elif m["role"] == "assistant":
                if m.get("raw") is not None:
                    content = m["raw"]  # unchanged, keeps thinking blocks valid
                else:
                    content = ([{"type": "text", "text": m["text"]}] if m.get("text") else []) + [
                        {"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["arguments"]}
                        for c in m.get("tool_calls", [])]
                out.append({"role": "assistant", "content": content})
            elif m["role"] == "tool":
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"],
                         "is_error": bool(m.get("is_error"))}
                # All results for one assistant turn go back in a single user message.
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
        return out

    @staticmethod
    def parse(resp: Any, latency_ms: float, model: str) -> Turn:
        text, calls = [], []
        for b in resp.content:
            if b.type == "text":
                text.append(b.text)
            elif b.type == "tool_use":
                calls.append(ToolCall(id=b.id, name=b.name, arguments=dict(b.input or {})))
        raw = [b.model_dump(mode="json", exclude_none=True) for b in resp.content]
        usage = Usage(getattr(resp.usage, "input_tokens", 0) or 0, getattr(resp.usage, "output_tokens", 0) or 0)
        return Turn(text="\n".join(text), tool_calls=calls, usage=usage, latency_ms=latency_ms,
                    stop_reason=str(resp.stop_reason), model=getattr(resp, "model", model) or model, raw=raw)

    def complete(self, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec]) -> Turn:
        t0 = time.perf_counter()
        resp = self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=system,
            tools=self.convert_tools(tools),
            tool_choice={"type": "auto"},
            messages=self.convert_messages(messages),
            output_config={"effort": self.effort},
            # Server-side fallback if a safety classifier declines the request.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        return self.parse(resp, (time.perf_counter() - t0) * 1000, self.model)
