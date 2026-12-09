"""Deterministic pre- and post-execution gates.

Plain Python over verified facts. No model output is read here: the only
inputs are the request (identifiers), the policy and the fact store.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .facts import FactStore, Lookup
from .models import (Booking, Cabin, GateResult, OnFail, PostGateResult, RuleOutcome, RuleResult, TripRequest,
                     Verdict)
from .policy import Policy, combine

EPS = 1e-9


def _money(x: float) -> float:
    return round(x + 0.0, 2)


def evaluate(policy: Policy, request: TripRequest, facts: FactStore, now: datetime) -> GateResult:
    rules = policy.rules
    L = Lookup(facts, now, rules.verified_facts.max_fact_age_seconds)

    emp = L.usable("employee", request.employee_id)
    bud = L.usable("budget", request.cost_center)
    dest = L.usable("destination", request.destination.strip())
    offer = L.usable("offer", request.offer_id)
    hotel = L.usable("hotel", request.hotel_id)
    o = offer.value if offer else None
    h = hotel.value if hotel else None
    lowest = (L.usable("lowest_fare", f"{o['origin']}|{o['destination_code']}|{o['depart_date']}|{o['cabin']}")
              if o else None)
    cap = L.usable("lodging_cap", h["city"]) if h else None

    rates: dict[str, float] = {}

    def to_usd(amount: float, currency: str) -> float | None:
        cur = currency.upper()
        if cur == "USD":
            return float(amount)
        if cur not in rates:
            fx = L.usable("fx", cur)
            if fx is None:
                return None
            rates[cur] = float(fx.value["usd_per_unit"])
        return _money(float(amount) * rates[cur])

    price_usd = to_usd(o["price"], o["currency"]) if o else None
    low_usd = to_usd(lowest.value["lowest_price"], lowest.value["currency"]) if lowest else None
    nightly_usd = to_usd(h["nightly_rate"], h["currency"]) if h else None

    # Cross-system consistency checks feed R8.
    e = emp.value if emp else None
    d = dest.value if dest else None
    if e and e.get("found") and e.get("cost_center") != request.cost_center:
        L.conflict(f"HR lists cost center {e.get('cost_center')} for {request.employee_id}, "
                   f"request says {request.cost_center}")
    if o and not o.get("valid", False):
        L.conflict(f"offer {request.offer_id} expired at {o.get('expires_at')}")
    if o and d and o.get("destination_country") != d.get("country"):
        L.conflict(f"offer flies to {o.get('destination_country')} but destination resolves to {d.get('country')}")
    if h and int(h.get("nights", -1)) != request.nights:
        L.conflict(f"hotel quote is for {h.get('nights')} nights, request says {request.nights}")

    results: list[RuleResult] = []

    def add(rule: Any, name: str, outcome: RuleOutcome, message: str, *ev: Any) -> None:
        if not rule.enabled:
            return
        results.append(RuleResult(rule_id=rule.id, name=name, outcome=outcome, on_fail=rule.on_fail,
                                  message=message, evidence=[f.call_id for f in ev if f is not None]))

    P, F, U = RuleOutcome.passed, RuleOutcome.failed, RuleOutcome.unverifiable

    # R1 active employee
    r = rules.active_employee
    if e is None:
        add(r, "active_employee", U, "HR record not verified")
    elif not e.get("found"):
        add(r, "active_employee", F, f"{request.employee_id} not found in HR", emp)
    elif e.get("status") != "active":
        add(r, "active_employee", F, f"{request.employee_id} status is {e.get('status')}", emp)
    else:
        add(r, "active_employee", P, f"{request.employee_id} is active", emp)

    # R2 sanctions / R2b advisory
    if d is None:
        add(rules.sanctions, "sanctions", U, "destination not verified")
        add(rules.travel_advisory, "travel_advisory", U, "destination not verified")
    else:
        where = f"{d['city']}, {d['country']}"
        add(rules.sanctions, "sanctions", F if d["sanctioned"] else P,
            f"{where} is {'sanctioned' if d['sanctioned'] else 'not sanctioned'}", dest)
        lvl, mx = d["advisory_level"], rules.travel_advisory.max_level
        add(rules.travel_advisory, "travel_advisory", F if lvl > mx else P,
            f"{where} advisory level {lvl} (max {mx})", dest)

    # R3 advance booking
    r = rules.advance_booking
    if o is None or d is None:
        add(r, "advance_booking", U, "offer or destination not verified")
    else:
        intl = o["origin_country"] != d["country"]
        need = r.international_days if intl else r.domestic_days
        days = (date.fromisoformat(str(o["depart_date"])) - now.date()).days
        add(r, "advance_booking", F if days < need else P,
            f"{days} days ahead, {'international' if intl else 'domestic'} minimum {need}", offer, dest)

    # R4 cabin
    r = rules.cabin_class
    if o is None:
        add(r, "cabin_class", U, "offer not verified")
    else:
        cabin, hrs = Cabin(o["cabin"]), float(o["duration_hours"])
        if cabin in r.approval_required:
            add(r, "cabin_class", F, f"{cabin.value} always needs approval", offer)
        elif cabin == Cabin.premium_economy and hrs < r.premium_economy_min_hours - EPS:
            add(r, "cabin_class", F, f"premium economy on a {hrs}h flight (min {r.premium_economy_min_hours}h)", offer)
        else:
            add(r, "cabin_class", P, f"{cabin.value} on a {hrs}h flight", offer)

    # R5 fare reasonableness
    r = rules.fare_reasonableness
    if price_usd is None or low_usd is None:
        add(r, "fare_reasonableness", U, "fare, lowest comparable fare or FX rate not verified")
    else:
        allowed = _money(low_usd + combine(low_usd * r.max_over_pct / 100, r.max_over_abs, r.combine))
        add(r, "fare_reasonableness", F if price_usd > allowed + EPS else P,
            f"fare ${price_usd:,.2f} vs lowest ${low_usd:,.2f} (limit ${allowed:,.2f})", offer, lowest)

    # R6 hotel cap
    r = rules.hotel_cap
    if nightly_usd is None or cap is None:
        add(r, "hotel_cap", U, "hotel rate, lodging cap or FX rate not verified")
    else:
        c = float(cap.value["cap_usd"])
        add(r, "hotel_cap", F if nightly_usd > c + EPS else P,
            f"${nightly_usd:,.2f}/night vs {h['city']} cap ${c:,.2f}", hotel, cap)

    # R7 budget
    r = rules.budget
    total_usd = None
    if price_usd is not None and nightly_usd is not None:
        total_usd = _money(price_usd + nightly_usd * request.nights)
    if bud is None or total_usd is None:
        add(r, "budget", U, "budget or trip cost not verified")
    else:
        rem = float(bud.value["remaining_usd"])
        add(r, "budget", F if total_usd > rem + EPS else P,
            f"trip ${total_usd:,.2f} vs remaining ${rem:,.2f}", bud, offer, hotel)

    # R8 verified, fresh, consistent facts (always last, always on)
    r = rules.verified_facts
    if L.problems:
        add(r, "verified_facts", F, "; ".join(L.problems))
    else:
        add(r, "verified_facts", P, "all facts verified in this run, fresh and consistent")

    verdict = _verdict(results)
    snapshot = None
    if o and h and total_usd is not None:
        snapshot = {"offer": o, "hotel": h, "nights": request.nights, "total_usd": total_usd,
                    "fx": {"USD": 1.0, **rates}}
    return GateResult(verdict=verdict, rules=results, policy_id=policy.policy_id, policy_version=policy.version,
                      policy_hash=policy.content_hash, evaluated_at=now, approved_snapshot=snapshot)


def _verdict(results: list[RuleResult]) -> Verdict:
    if any(r.outcome == RuleOutcome.failed and r.on_fail == OnFail.reject for r in results):
        return Verdict.reject
    if any(r.outcome != RuleOutcome.passed for r in results):
        return Verdict.escalate  # includes unverifiable reject-rules: never reject or approve on unknowns
    return Verdict.eligible


def post_check(policy: Policy, snapshot: dict[str, Any], booking: Booking) -> PostGateResult:
    """Compare what was booked with what the human confirmed (D-015)."""
    o, h, fx = snapshot["offer"], snapshot["hotel"], snapshot["fx"]
    mismatches: list[str] = []
    checks = {
        "offer_id": (booking.offer_id, o["offer_id"]),
        "flight_numbers": (booking.flight_numbers, list(o["flight_numbers"])),
        "depart_date": (str(booking.depart_date), str(o["depart_date"])),
        "return_date": (str(booking.return_date) if booking.return_date else None,
                        str(o["return_date"]) if o.get("return_date") else None),
        "cabin": (booking.cabin.value, o["cabin"]),
        "hotel_id": (booking.hotel_id, h["hotel_id"]),
        "nights": (booking.nights, snapshot["nights"]),
    }
    for field, (got, want) in checks.items():
        if got != want:
            mismatches.append(f"{field}: booked {got!r}, approved {want!r}")

    approved = float(snapshot["total_usd"])
    pb = policy.post_booking
    tol = _money(combine(pb.price_tolerance_abs, approved * pb.price_tolerance_pct / 100, pb.combine))
    booked = None
    if booking.flight_currency.upper() in fx and booking.hotel_currency.upper() in fx:
        booked = _money(booking.flight_price * fx[booking.flight_currency.upper()]
                        + _money(booking.nightly_rate * fx[booking.hotel_currency.upper()]) * booking.nights)
        if booked > approved + tol + EPS:
            mismatches.append(f"price: booked ${booked:,.2f} exceeds approved ${approved:,.2f} + tolerance ${tol:,.2f}")
    else:
        mismatches.append("currency changed between approval and booking")
    return PostGateResult(ok=not mismatches, mismatches=mismatches, approved_total_usd=approved,
                          booked_total_usd=booked, tolerance_usd=tol)
