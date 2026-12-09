"""Deterministic, offline stand-in for an LLM.

It calls every tool a diligent agent would, in dependency order, and then writes
a short recommendation. No API key, no network, no randomness. Used for CI,
for the demo without keys, and as the "perfect tool caller" baseline that the
real models are compared against.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ..tools import ToolSpec
from .base import ToolCall, Turn, Usage

_REQ = re.compile(r"<request_json>(.*?)</request_json>", re.S)


def extract_request(messages: list[dict[str, Any]]) -> dict[str, Any]:
    m = _REQ.search(messages[0]["content"])
    return json.loads(m.group(1)) if m else {}


def _ok(results: dict[str, dict[str, Any]], name: str) -> dict[str, Any] | None:
    r = results.get(name)
    return r["result"] if r and r.get("status") == "ok" else None


class ScriptedProvider:
    name = "scripted"
    model = "scripted-v1"

    def complete(self, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec]) -> Turn:
        req = extract_request(messages)
        made: set[tuple[str, str]] = set()
        results: dict[str, dict[str, Any]] = {}
        names: dict[str, str] = {}
        for m in messages:
            if m["role"] == "assistant":
                for c in m.get("tool_calls", []):
                    made.add((c["name"], json.dumps(c["arguments"], sort_keys=True)))
                    names[c["id"]] = c["name"]
            elif m["role"] == "tool":
                results[names.get(m["tool_call_id"], m["name"])] = json.loads(m["content"])

        wanted: list[tuple[str, dict[str, Any]]] = [
            ("get_employee", {"employee_id": req.get("employee_id", "")}),
            ("get_cost_center_budget", {"cost_center": req.get("cost_center", "")}),
            ("check_destination", {"destination": req.get("destination", "")}),
            ("price_offer", {"offer_id": req.get("offer_id", "")}),
            ("get_hotel_rate", {"hotel_id": req.get("hotel_id", ""), "nights": int(req.get("nights", 1))}),
        ]
        currencies: set[str] = set()
        offer = _ok(results, "price_offer")
        if offer:
            wanted.append(("search_lowest_fare", {"origin": offer["origin"], "destination_code": offer["destination_code"],
                                                  "depart_date": str(offer["depart_date"]), "cabin": offer["cabin"]}))
            currencies.add(offer["currency"])
        hotel = _ok(results, "get_hotel_rate")
        if hotel:
            wanted.append(("get_lodging_cap", {"city": hotel["city"]}))
            currencies.add(hotel["currency"])
        low = _ok(results, "search_lowest_fare")
        if low:
            currencies.add(low["currency"])
        for cur in sorted(c for c in currencies if c.upper() != "USD"):
            wanted.append(("get_fx_rate", {"currency": cur}))

        step = sum(1 for m in messages if m["role"] == "assistant")
        todo = [(n, a) for n, a in wanted if (n, json.dumps(a, sort_keys=True)) not in made]
        if todo:
            calls = [ToolCall(id=f"call_{step}_{i}", name=n, arguments=a) for i, (n, a) in enumerate(todo)]
            return Turn(text="", tool_calls=calls, usage=Usage(), latency_ms=0.0, stop_reason="tool_use",
                        model=self.model)
        problems = [n for n, r in results.items() if r.get("status") != "ok"]
        text = ("Facts gathered for every policy rule. " +
                (f"Some systems did not return usable data ({', '.join(sorted(problems))}); a human should review."
                 if problems else "No system errors. The policy gate decides the verdict."))
        return Turn(text=text, tool_calls=[], usage=Usage(), latency_ms=0.0, stop_reason="end_turn", model=self.model)
