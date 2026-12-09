"""Provider-neutral types for the agent loop (D-017).

Messages use one neutral shape; each adapter converts to and from its SDK.

    {"role": "user", "content": str}
    {"role": "assistant", "text": str, "tool_calls": [ToolCall-as-dict], "raw": provider-native or None}
    {"role": "tool", "tool_call_id": str, "name": str, "content": str, "is_error": bool}

`raw` keeps the provider's own assistant content (e.g. Anthropic thinking blocks)
so a same-provider round trip sends it back unchanged.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from ..tools import ToolSpec


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Turn:
    text: str
    tool_calls: list[ToolCall]
    usage: Usage
    latency_ms: float
    stop_reason: str
    model: str
    raw: Any = None

    def to_record(self) -> dict[str, Any]:
        d = asdict(self)
        return d

    @classmethod
    def from_record(cls, d: dict[str, Any]) -> "Turn":
        return cls(text=d["text"], tool_calls=[ToolCall(**t) for t in d["tool_calls"]], usage=Usage(**d["usage"]),
                   latency_ms=d["latency_ms"], stop_reason=d["stop_reason"], model=d["model"], raw=d.get("raw"))


class Provider(Protocol):
    name: str
    model: str

    def complete(self, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec]) -> Turn: ...


@dataclass
class Pricing:
    input_per_mtok: float
    output_per_mtok: float

    def cost(self, usage: Usage) -> float:
        return usage.input_tokens / 1e6 * self.input_per_mtok + usage.output_tokens / 1e6 * self.output_per_mtok


@dataclass
class ProviderConfig:
    provider: str
    model: str | None = None
    effort: str | None = None
    recordings: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
