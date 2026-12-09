"""Provider adapters: anthropic, openai, scripted (offline), replay (recorded)."""

from __future__ import annotations

from .base import Provider, ToolCall, Turn, Usage


def make_provider(name: str, model: str | None = None, effort: str | None = None) -> Provider:
    if name == "anthropic":
        from .anthropic_adapter import AnthropicProvider

        return AnthropicProvider(model=model, effort=effort)
    if name == "openai":
        from .openai_adapter import OpenAIProvider

        return OpenAIProvider(model=model, effort=effort)
    if name == "scripted":
        from .scripted import ScriptedProvider

        return ScriptedProvider()
    raise ValueError(f"unknown provider {name!r} (anthropic, openai, scripted)")


__all__ = ["Provider", "ToolCall", "Turn", "Usage", "make_provider"]
