"""Load trip cases: a request plus a mock-world patch over the base world."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from .mocks import deep_merge
from .models import TripRequest, Verdict

REPO = Path(__file__).resolve().parents[2]
BASE_WORLD = REPO / "evals" / "base_world.yaml"


class Expected(BaseModel):
    verdict: Verdict
    failing_rules: list[str] = Field(default_factory=list)
    final_status: str | None = None


class Case(BaseModel):
    id: str
    category: str = "general"
    description: str = ""
    request: TripRequest
    world: dict[str, Any]
    expected: Expected | None = None
    decision: Literal["approve", "deny"] = "approve"


def _base() -> dict[str, Any]:
    return yaml.safe_load(BASE_WORLD.read_text())


def build_case(raw: dict[str, Any], base: dict[str, Any] | None = None) -> Case:
    base = base or _base()
    data = dict(raw)
    data["request"] = deep_merge(base["request"], raw.get("request") or {})
    data["request"].setdefault("request_id", raw["id"])
    data["world"] = deep_merge(base["world"], raw.get("world") or {})
    return Case.model_validate(data)


def load_cases(path: str | Path) -> list[Case]:
    raw = yaml.safe_load(Path(path).read_text())
    base = _base()
    items = raw["cases"] if isinstance(raw, dict) and "cases" in raw else [raw]
    return [build_case(item, base) for item in items]
