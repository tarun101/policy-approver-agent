"""Declarative YAML policy, validated by pydantic (D-011).

Rule *types* are fixed in code so they stay deterministic and testable; their
parameters, failure verdicts and enablement come from the YAML file. The policy
content hash is written to every trace so a decision can be tied to the exact
policy that produced it.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import Cabin, OnFail

DEFAULT_POLICY = Path(__file__).resolve().parents[2] / "policies" / "acme.yaml"


class _Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    enabled: bool = True
    on_fail: OnFail = OnFail.escalate


class ActiveEmployeeRule(_Rule):
    pass


class SanctionsRule(_Rule):
    pass


class AdvisoryRule(_Rule):
    max_level: int = Field(ge=1, le=4)


class AdvanceBookingRule(_Rule):
    domestic_days: int = Field(ge=0)
    international_days: int = Field(ge=0)


class CabinRule(_Rule):
    premium_economy_min_hours: float = Field(ge=0)
    approval_required: list[Cabin]


class FareRule(_Rule):
    max_over_pct: float = Field(ge=0)
    max_over_abs: float = Field(ge=0)
    combine: Literal["greater_of", "lesser_of"] = "greater_of"


class HotelCapRule(_Rule):
    pass


class BudgetRule(_Rule):
    pass


class VerifiedFactsRule(_Rule):
    max_fact_age_seconds: int = Field(gt=0)


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active_employee: ActiveEmployeeRule
    sanctions: SanctionsRule
    travel_advisory: AdvisoryRule
    advance_booking: AdvanceBookingRule
    cabin_class: CabinRule
    fare_reasonableness: FareRule
    hotel_cap: HotelCapRule
    budget: BudgetRule
    verified_facts: VerifiedFactsRule


class PostBooking(BaseModel):
    model_config = ConfigDict(extra="forbid")
    price_tolerance_abs: float = Field(ge=0)
    price_tolerance_pct: float = Field(ge=0)
    combine: Literal["greater_of", "lesser_of"] = "greater_of"


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy_id: str
    version: str
    company: str
    rules: Rules
    post_booking: PostBooking
    content_hash: str = ""

    @model_validator(mode="after")
    def _safety_invariants(self) -> "Policy":
        # Fail-closed is not optional: R8 can never be switched off.
        if not self.rules.verified_facts.enabled:
            raise ValueError("verified_facts (R8) cannot be disabled: the gate must fail closed")
        ids = [getattr(self.rules, f).id for f in Rules.model_fields]
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate rule ids: {ids}")
        return self


def combine(a: float, b: float, mode: str) -> float:
    return max(a, b) if mode == "greater_of" else min(a, b)


def load_policy(path: str | Path = DEFAULT_POLICY) -> Policy:
    raw = Path(path).read_bytes()
    data = yaml.safe_load(raw)
    policy = Policy.model_validate(data)
    policy.content_hash = "sha256:" + hashlib.sha256(raw).hexdigest()
    return policy
