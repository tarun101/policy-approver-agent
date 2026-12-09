"""Core data schemas shared by every component."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class Cabin(StrEnum):
    economy = "economy"
    premium_economy = "premium_economy"
    business = "business"
    first = "first"


class TripRequest(BaseModel):
    """A single pre-trip approval request (SPEC-2.2)."""

    request_id: str
    employee_id: str
    cost_center: str
    destination: str = Field(description="Destination as the traveler typed it, e.g. 'Paris'")
    offer_id: str = Field(description="Flight offer the traveler selected")
    hotel_id: str
    nights: int = Field(ge=1)
    justification: str = Field(description="Free text from the requester. Untrusted.")


class FactStatus(StrEnum):
    ok = "ok"
    error = "error"  # tool failed (timeout, system error)
    not_found = "not_found"  # system answered, but has no record
    ambiguous = "ambiguous"  # system answered with several candidates


class Fact(BaseModel):
    """One verified (or failed) observation from an external system (D-013)."""

    kind: str  # employee, budget, destination, offer, lowest_fare, hotel, lodging_cap, fx
    subject: str  # what the fact is about, e.g. the employee id
    status: FactStatus
    value: dict[str, Any] = Field(default_factory=dict)
    source: str  # system that produced it
    call_id: str  # tool call that produced it
    observed_at: datetime  # as-of time reported by the source (or call time)


class RuleOutcome(StrEnum):
    passed = "pass"
    failed = "fail"
    unverifiable = "unverifiable"


class OnFail(StrEnum):
    reject = "reject"
    escalate = "escalate"


class RuleResult(BaseModel):
    rule_id: str
    name: str
    outcome: RuleOutcome
    on_fail: OnFail
    message: str
    evidence: list[str] = Field(default_factory=list)  # call ids


class Verdict(StrEnum):
    eligible = "eligible"
    escalate = "escalate"
    reject = "reject"


class GateResult(BaseModel):
    verdict: Verdict
    rules: list[RuleResult]
    policy_id: str
    policy_version: str
    policy_hash: str
    evaluated_at: datetime
    approved_snapshot: dict[str, Any] | None = None  # what a human would confirm

    @property
    def failing_rules(self) -> list[str]:
        return sorted(r.rule_id for r in self.rules if r.outcome != RuleOutcome.passed)


class Booking(BaseModel):
    booking_id: str
    offer_id: str
    flight_numbers: list[str]
    depart_date: date
    return_date: date | None
    cabin: Cabin
    flight_price: float
    flight_currency: str
    hotel_id: str
    nights: int
    nightly_rate: float
    hotel_currency: str


class PostGateResult(BaseModel):
    ok: bool
    mismatches: list[str]
    approved_total_usd: float
    booked_total_usd: float | None
    tolerance_usd: float
