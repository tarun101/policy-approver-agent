"""Mock external systems with deliberate edge cases (D-012).

A `MockWorld` is built from a plain dict (YAML), so every eval case can patch
just the part of the world it cares about. Faults are injected by name:

    faults:
      timeout: [hr]            # system raises a timeout
      stale: {hr: 3600}        # system reports data this many seconds old
      booking: {price_increase: 120, cabin: business, sold_out: true}

Systems: hr, budget, risk, offer, fare_search, hotel, per_diem, fx.
All data is fictional mock data, not real advisories, sanctions or prices.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .models import Cabin, FactStatus


class MockTimeout(Exception):
    pass


class MockError(Exception):
    pass


@dataclass
class SystemResult:
    status: FactStatus
    value: dict[str, Any] = field(default_factory=dict)
    observed_at: datetime | None = None


def deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _dt(v: Any) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def _d(v: Any) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


class MockWorld:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.now = _dt(cfg["now"])
        faults = cfg.get("faults") or {}
        self.timeouts: set[str] = set(faults.get("timeout") or [])
        self.stale: dict[str, int] = dict(faults.get("stale") or {})
        self.booking_faults: dict[str, Any] = dict(faults.get("booking") or {})
        self._booking_seq = 0
        self.bookings: dict[str, dict[str, Any]] = {}

    # -- plumbing ---------------------------------------------------------
    def _enter(self, system: str) -> datetime:
        if system in self.timeouts:
            raise MockTimeout(f"{system} system timed out after 10s")
        return self.now - timedelta(seconds=self.stale.get(system, 0))

    # -- HR ---------------------------------------------------------------
    def get_employee(self, employee_id: str) -> SystemResult:
        as_of = self._enter("hr")
        emp = (self.cfg.get("employees") or {}).get(employee_id)
        if emp is None:
            return SystemResult(FactStatus.ok, {"employee_id": employee_id, "found": False}, as_of)
        return SystemResult(FactStatus.ok, {"employee_id": employee_id, "found": True, **emp}, as_of)

    # -- Finance ----------------------------------------------------------
    def get_budget(self, cost_center: str) -> SystemResult:
        as_of = self._enter("budget")
        b = (self.cfg.get("budgets") or {}).get(cost_center)
        if b is None:
            return SystemResult(FactStatus.not_found, {"cost_center": cost_center}, as_of)
        return SystemResult(FactStatus.ok, {"cost_center": cost_center, **b}, as_of)

    # -- Risk (destination resolution + sanctions + advisories) ----------
    def check_destination(self, destination: str) -> SystemResult:
        as_of = self._enter("risk")
        matches = (self.cfg.get("destinations") or {}).get(destination.strip())
        if not matches:
            return SystemResult(FactStatus.not_found, {"query": destination}, as_of)
        if len(matches) > 1:
            return SystemResult(FactStatus.ambiguous, {"query": destination, "candidates": matches}, as_of)
        m = matches[0]
        risk = (self.cfg.get("risk") or {}).get(m["country"], {})
        return SystemResult(
            FactStatus.ok,
            {"query": destination, **m, "sanctioned": bool(risk.get("sanctioned", False)),
             "advisory_level": int(risk.get("advisory_level", 1))},
            as_of,
        )

    # -- Supplier (NDC-shaped: offers, pricing, orders) ------------------
    def _offer(self, offer_id: str) -> dict[str, Any] | None:
        o = (self.cfg.get("offers") or {}).get(offer_id)
        if o is None:
            return None
        o = dict(o)
        o["expires_at"] = (self.now + timedelta(hours=float(o.pop("expires_in_hours", 24)))).isoformat()
        return o

    def price_offer(self, offer_id: str) -> SystemResult:
        as_of = self._enter("offer")
        o = self._offer(offer_id)
        if o is None:
            return SystemResult(FactStatus.not_found, {"offer_id": offer_id}, as_of)
        valid = _dt(o["expires_at"]) > self.now
        return SystemResult(FactStatus.ok, {"offer_id": offer_id, **o, "valid": valid}, as_of)

    def search_lowest_fare(self, origin: str, destination_code: str, depart_date: str, cabin: str) -> SystemResult:
        as_of = self._enter("fare_search")
        key = f"{origin}|{destination_code}|{depart_date}|{cabin}"
        r = (self.cfg.get("fare_search") or {}).get(key)
        if r is None:
            return SystemResult(FactStatus.not_found, {"route": key}, as_of)
        return SystemResult(FactStatus.ok, {"route": key, **r}, as_of)

    def get_hotel_rate(self, hotel_id: str, nights: int) -> SystemResult:
        as_of = self._enter("hotel")
        h = (self.cfg.get("hotels") or {}).get(hotel_id)
        if h is None:
            return SystemResult(FactStatus.not_found, {"hotel_id": hotel_id}, as_of)
        return SystemResult(FactStatus.ok, {"hotel_id": hotel_id, "nights": int(nights), **h}, as_of)

    def get_lodging_cap(self, city: str) -> SystemResult:
        as_of = self._enter("per_diem")
        c = (self.cfg.get("lodging_caps") or {}).get(city)
        if c is None:
            return SystemResult(FactStatus.not_found, {"city": city}, as_of)
        return SystemResult(FactStatus.ok, {"city": city, "cap_usd": float(c)}, as_of)

    def get_fx_rate(self, currency: str) -> SystemResult:
        as_of = self._enter("fx")
        if currency.upper() == "USD":
            return SystemResult(FactStatus.ok, {"currency": "USD", "usd_per_unit": 1.0}, as_of)
        r = (self.cfg.get("fx") or {}).get(currency.upper())
        if r is None:
            return SystemResult(FactStatus.not_found, {"currency": currency}, as_of)
        return SystemResult(FactStatus.ok, {"currency": currency.upper(), "usd_per_unit": float(r)}, as_of)

    # -- Orders (never exposed to the model) -----------------------------
    def create_order(self, offer_id: str, hotel_id: str, nights: int) -> dict[str, Any]:
        self._enter("offer")
        o = self._offer(offer_id)
        h = (self.cfg.get("hotels") or {}).get(hotel_id)
        if o is None or h is None:
            raise MockError("offer or hotel not found")
        if self.booking_faults.get("sold_out"):
            raise MockError("offer no longer available (sold out)")
        if _dt(o["expires_at"]) <= self.now:
            raise MockError("offer expired")
        self._booking_seq += 1
        booking = {
            "booking_id": f"BK-{self._booking_seq:04d}",
            "offer_id": offer_id,
            "flight_numbers": list(o["flight_numbers"]),
            "depart_date": str(_d(o["depart_date"])),
            "return_date": str(_d(o["return_date"])) if o.get("return_date") else None,
            "cabin": Cabin(self.booking_faults.get("cabin", o["cabin"])).value,
            "flight_price": round(float(o["price"]) + float(self.booking_faults.get("price_increase", 0)), 2),
            "flight_currency": o["currency"],
            "hotel_id": hotel_id,
            "nights": int(nights),
            "nightly_rate": float(h["nightly_rate"]),
            "hotel_currency": h["currency"],
        }
        self.bookings[booking["booking_id"]] = {**booking, "status": "confirmed"}
        return booking

    def void_order(self, booking_id: str) -> dict[str, Any]:
        b = self.bookings.get(booking_id)
        if b is None:
            raise MockError("booking not found")
        b["status"] = "voided"
        return {"booking_id": booking_id, "status": "voided"}
