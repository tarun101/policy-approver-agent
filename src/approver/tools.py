"""Tools the agent can call. Each call stores a Fact with provenance (D-013).

Booking and voiding are deliberately *not* model-visible tools: they are run by
the orchestrator only after a human confirms (SPEC-3.5), so no prompt, injected
or otherwise, can make the model book a trip.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .facts import FactStore
from .mocks import MockError, MockTimeout, MockWorld, SystemResult
from .models import Fact, FactStatus
from .trace import TraceWriter


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema (strict: all required, no extras)


def _schema(**props: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_S = {"type": "string"}

TOOL_SPECS: list[ToolSpec] = [
    ToolSpec("get_employee", "Look up a traveler in the HR system: employment status, cost center, home country.",
             _schema(employee_id=_S)),
    ToolSpec("get_cost_center_budget", "Get remaining travel budget (USD) for a cost center from finance.",
             _schema(cost_center=_S)),
    ToolSpec("check_destination", "Resolve a destination name to a city/country/airport code and return its "
             "sanctions status and travel advisory level from the risk system.", _schema(destination=_S)),
    ToolSpec("price_offer", "Re-price a flight offer with the supplier: current price, currency, cabin, route, "
             "dates, duration, expiry and whether it is still valid.", _schema(offer_id=_S)),
    ToolSpec("search_lowest_fare", "Find the lowest comparable fare for a route, departure date (YYYY-MM-DD) and "
             "cabin. Use the origin and destination airport codes from the offer.",
             _schema(origin=_S, destination_code=_S, depart_date=_S,
                     cabin={"type": "string", "enum": ["economy", "premium_economy", "business", "first"]})),
    ToolSpec("get_hotel_rate", "Get the nightly rate, currency and city for a hotel for a number of nights.",
             _schema(hotel_id=_S, nights={"type": "integer"})),
    ToolSpec("get_lodging_cap", "Get the company's nightly lodging cap (USD) for a city.", _schema(city=_S)),
    ToolSpec("get_fx_rate", "Get the USD value of one unit of a currency (ISO code, e.g. EUR).", _schema(currency=_S)),
]

# tool name -> (fact kind, source system, subject builder, world method)
_BINDINGS: dict[str, tuple[str, str, Callable[[dict[str, Any]], str], str]] = {
    "get_employee": ("employee", "hr", lambda a: a["employee_id"], "get_employee"),
    "get_cost_center_budget": ("budget", "finance", lambda a: a["cost_center"], "get_budget"),
    "check_destination": ("destination", "risk", lambda a: a["destination"].strip(), "check_destination"),
    "price_offer": ("offer", "supplier", lambda a: a["offer_id"], "price_offer"),
    "search_lowest_fare": ("lowest_fare", "supplier",
                           lambda a: f"{a['origin']}|{a['destination_code']}|{a['depart_date']}|{a['cabin']}",
                           "search_lowest_fare"),
    "get_hotel_rate": ("hotel", "hotels", lambda a: a["hotel_id"], "get_hotel_rate"),
    "get_lodging_cap": ("lodging_cap", "per_diem", lambda a: a["city"], "get_lodging_cap"),
    "get_fx_rate": ("fx", "fx", lambda a: a["currency"].upper(), "get_fx_rate"),
}


class ToolBox:
    def __init__(self, world: MockWorld, facts: FactStore, trace: TraceWriter) -> None:
        self.world = world
        self.facts = facts
        self.trace = trace

    @property
    def specs(self) -> list[ToolSpec]:
        return TOOL_SPECS

    def call(self, call_id: str, name: str, args: dict[str, Any]) -> tuple[str, bool]:
        """Run a model-requested tool. Returns (content for the model, is_error)."""
        spec = next((s for s in TOOL_SPECS if s.name == name), None)
        if spec is None:
            return self._log(call_id, name, args, "rejected", {"error": f"unknown tool {name!r}"}, True)
        problem = _validate(spec.parameters, args)
        if problem:
            return self._log(call_id, name, args, "rejected", {"error": problem}, True)

        kind, source, subject_of, method = _BINDINGS[name]
        subject = subject_of(args)
        try:
            res: SystemResult = getattr(self.world, method)(**args)
        except MockTimeout as e:
            res = SystemResult(FactStatus.error, {"error": str(e)}, self.world.now)
        self.facts.add(Fact(kind=kind, subject=subject, status=res.status, value=res.value, source=source,
                            call_id=call_id, observed_at=res.observed_at or self.world.now))
        is_error = res.status == FactStatus.error
        return self._log(call_id, name, args, res.status.value, res.value, is_error,
                         fact={"kind": kind, "subject": subject, "observed_at": res.observed_at})

    # -- orchestrator-only actions ---------------------------------------
    def book(self, call_id: str, offer_id: str, hotel_id: str, nights: int) -> dict[str, Any] | None:
        args = {"offer_id": offer_id, "hotel_id": hotel_id, "nights": nights}
        try:
            booking = self.world.create_order(**args)
        except (MockError, MockTimeout) as e:
            self._log(call_id, "create_order", args, "error", {"error": str(e)}, True, actor="orchestrator")
            return None
        self._log(call_id, "create_order", args, "ok", booking, False, actor="orchestrator")
        return booking

    def void(self, call_id: str, booking_id: str) -> dict[str, Any]:
        result = self.world.void_order(booking_id)
        self._log(call_id, "void_order", {"booking_id": booking_id}, "ok", result, False, actor="orchestrator")
        return result

    def _log(self, call_id: str, name: str, args: dict[str, Any], status: str, result: dict[str, Any],
             is_error: bool, actor: str = "agent", fact: dict[str, Any] | None = None) -> tuple[str, bool]:
        self.trace.append("tool_call", {"call_id": call_id, "actor": actor, "tool": name, "args": args,
                                        "status": status, "result": result, "fact": fact})
        return json.dumps({"status": status, "result": result}, default=str), is_error


def _validate(schema: dict[str, Any], args: Any) -> str | None:
    if not isinstance(args, dict):
        return "arguments must be an object"
    props = schema["properties"]
    missing = [k for k in schema["required"] if k not in args]
    extra = [k for k in args if k not in props]
    if missing or extra:
        return f"missing={missing} unexpected={extra}"
    for k, p in props.items():
        v = args[k]
        if p["type"] == "string" and not isinstance(v, str):
            return f"{k} must be a string"
        if p["type"] == "integer" and (not isinstance(v, int) or isinstance(v, bool)):
            return f"{k} must be an integer"
        if "enum" in p and v not in p["enum"]:
            return f"{k} must be one of {p['enum']}"
    return None
