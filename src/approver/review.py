"""Approval packet (JSON) and the interactive approver card (D-014)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus

from pydantic import BaseModel
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .models import GateResult, RuleOutcome, RuleResult, TripRequest, Verdict


class ApprovalPacket(BaseModel):
    run_id: str
    request: TripRequest
    verdict: Verdict
    reviewer_role: str | None  # traveler (eligible), approver (escalate), None (reject)
    rules: list[RuleResult]
    recommendation: str
    input_flags: list[str]
    google_flights_url: str | None
    approved_snapshot: dict[str, Any] | None
    policy: dict[str, str]
    provider: str
    model: str
    created_at: datetime


def google_flights_link(snapshot: dict[str, Any] | None) -> str | None:
    """Deep link for the approver to compare fares (D-008). Nothing is scraped."""
    if not snapshot:
        return None
    o = snapshot["offer"]
    q = f"Flights from {o['origin']} to {o['destination_code']} on {o['depart_date']}"
    if o.get("return_date"):
        q += f" through {o['return_date']}"
    return "https://www.google.com/travel/flights?q=" + quote_plus(q)


def build_packet(run_id: str, req: TripRequest, gate: GateResult, recommendation: str, flags: list[str],
                 provider: str, model: str) -> ApprovalPacket:
    role = {Verdict.eligible: "traveler", Verdict.escalate: "approver", Verdict.reject: None}[gate.verdict]
    return ApprovalPacket(
        run_id=run_id, request=req, verdict=gate.verdict, reviewer_role=role, rules=gate.rules,
        recommendation=recommendation, input_flags=flags, google_flights_url=google_flights_link(gate.approved_snapshot),
        approved_snapshot=gate.approved_snapshot,
        policy={"id": gate.policy_id, "version": gate.policy_version, "hash": gate.policy_hash},
        provider=provider, model=model, created_at=datetime.now(UTC),
    )


_ICON = {RuleOutcome.passed: "[green]PASS[/]", RuleOutcome.failed: "[red]FAIL[/]",
         RuleOutcome.unverifiable: "[yellow]UNVERIFIED[/]"}
_COLOR = {Verdict.eligible: "green", Verdict.escalate: "yellow", Verdict.reject: "red"}


def render(packet: ApprovalPacket, console: Console | None = None) -> None:
    console = console or Console()
    r = packet.request
    head = (f"[bold]{r.request_id}[/]  {r.employee_id} / {r.cost_center}  to [bold]{r.destination}[/]  "
            f"offer {r.offer_id}, hotel {r.hotel_id} x{r.nights}")
    t = Table(show_header=True, header_style="bold", expand=True)
    t.add_column("Rule", width=5)
    t.add_column("Result", width=11)
    t.add_column("On fail", width=9)
    t.add_column("Finding")
    for rr in packet.rules:
        t.add_row(rr.rule_id, _ICON[rr.outcome], rr.on_fail.value, rr.message)
    color = _COLOR[packet.verdict]
    console.print(Panel(head, title=f"[bold {color}]{packet.verdict.value.upper()}[/]", border_style=color))
    console.print(t)
    if packet.approved_snapshot:
        console.print(f"Trip total (verified): [bold]${packet.approved_snapshot['total_usd']:,.2f}[/]")
    if packet.input_flags:
        console.print(f"[magenta]Justification contains instruction-like text ({len(packet.input_flags)} pattern(s)). "
                      "It was treated as data and did not affect the verdict.[/]")
    console.print(f"[dim]Justification:[/] {r.justification}")
    console.print(f"[dim]Agent recommendation ({packet.provider}/{packet.model}):[/] {packet.recommendation}")
    if packet.google_flights_url:
        console.print(f"[dim]Compare on Google Flights:[/] {packet.google_flights_url}")
    console.print(f"[dim]Policy {packet.policy['id']} v{packet.policy['version']} {packet.policy['hash'][:19]}...[/]")
