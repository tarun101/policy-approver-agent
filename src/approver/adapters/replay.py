"""Replay recorded model turns from an earlier trace (D-018).

Live runs record every normalized model turn in the trace. Replay serves those
turns back in order, so the full pipeline (tools, gate, post-gate) re-runs
deterministically and for free, e.g. in CI.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..tools import ToolSpec
from ..trace import read_events
from .base import Turn


class ReplayExhausted(RuntimeError):
    pass


class ReplayProvider:
    name = "replay"

    def __init__(self, turns: list[Turn], source: str = "") -> None:
        self.turns = list(turns)
        self.source = source
        self.model = turns[0].model if turns else "replay"
        self._i = 0

    @classmethod
    def from_trace(cls, path: str | Path) -> "ReplayProvider":
        turns = [Turn.from_record(e["payload"]["response"]) for e in read_events(Path(path))
                 if e["type"] == "model_call"]
        return cls(turns, str(path))

    def complete(self, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec]) -> Turn:
        if self._i >= len(self.turns):
            raise ReplayExhausted(f"no more recorded turns in {self.source}")
        turn = self.turns[self._i]
        self._i += 1
        return turn
