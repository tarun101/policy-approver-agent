"""Orchestrator: agent -> pre-gate -> human -> booking -> post-gate.

Split in two so a human can review later: `prepare` runs the agent and the gate
and saves an approval packet; `complete` records the human decision, books
(only on approval), runs the post-execution gate and voids on mismatch.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .adapters.base import Provider, Usage
from .agent import run_agent
from .cases import Case
from .facts import FactStore
from .gate import evaluate, post_check
from .mocks import MockWorld
from .models import Booking, GateResult, PostGateResult, Verdict
from .policy import Policy
from .review import ApprovalPacket, build_packet
from .screening import screen
from .tools import ToolBox
from .trace import TraceWriter

DEFAULT_RUNS = Path("runs")


@dataclass
class Decision:
    approved: bool
    actor: str  # traveler | approver
    note: str = ""
    request_info: bool = False


@dataclass
class RunOutcome:
    run_id: str
    run_dir: Path
    verdict: Verdict
    failing_rules: list[str]
    status: str
    packet: ApprovalPacket
    usage: Usage = field(default_factory=Usage)
    latency_ms: float = 0.0
    model_turns: int = 0
    post: PostGateResult | None = None
    booking_id: str | None = None

    @property
    def trace_path(self) -> Path:
        return self.run_dir / "trace.jsonl"


def prepare(case: Case, provider: Provider, policy: Policy, runs_dir: Path = DEFAULT_RUNS,
            run_id: str | None = None) -> RunOutcome:
    run_id = run_id or f"{case.request.request_id}-{uuid.uuid4().hex[:8]}"
    run_dir = Path(runs_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "case.json").write_text(case.model_dump_json(indent=2))

    trace = TraceWriter(run_dir / "trace.jsonl", run_id)
    world = MockWorld(case.world)
    req = case.request
    trace.append("run_started", {"request": req.model_dump(), "case_id": case.id, "provider": provider.name,
                                 "model": provider.model, "policy": {"id": policy.policy_id, "version": policy.version,
                                                                     "hash": policy.content_hash},
                                 "world_now": world.now})
    flags = screen(req.justification)
    trace.append("input_screened", {"field": "justification", "flags": flags})

    facts = FactStore()
    tools = ToolBox(world, facts, trace)
    agent = run_agent(provider, tools, trace, req)

    gate: GateResult = evaluate(policy, req, facts, world.now)
    trace.append("gate_verdict", {"verdict": gate.verdict.value, "failing_rules": gate.failing_rules,
                                  "rules": [r.model_dump() for r in gate.rules],
                                  "approved_snapshot": gate.approved_snapshot})
    packet = build_packet(run_id, req, gate, agent.recommendation, flags, provider.name, provider.model)
    (run_dir / "packet.json").write_text(packet.model_dump_json(indent=2))
    trace.append("approval_packet", {"path": "packet.json", "reviewer_role": packet.reviewer_role})

    status = {Verdict.reject: "rejected", Verdict.eligible: "awaiting_traveler",
              Verdict.escalate: "awaiting_approver"}[gate.verdict]
    trace.append("run_status", {"status": status})
    return RunOutcome(run_id=run_id, run_dir=run_dir, verdict=gate.verdict, failing_rules=gate.failing_rules,
                      status=status, packet=packet, usage=agent.usage, latency_ms=agent.latency_ms,
                      model_turns=len(agent.turns))


def load_packet(run_dir: Path) -> ApprovalPacket:
    return ApprovalPacket.model_validate_json((Path(run_dir) / "packet.json").read_text())


def complete(run_dir: Path, decision: Decision, policy: Policy) -> tuple[str, PostGateResult | None, str | None]:
    """Apply a human decision. Returns (status, post-gate result, booking id)."""
    run_dir = Path(run_dir)
    packet = load_packet(run_dir)
    case = Case.model_validate_json((run_dir / "case.json").read_text())
    trace = TraceWriter(run_dir / "trace.jsonl", packet.run_id)

    def finish(status: str, post: PostGateResult | None = None, booking_id: str | None = None):
        trace.append("run_status", {"status": status})
        return status, post, booking_id

    if packet.verdict == Verdict.reject:
        trace.append("human_decision", {"ignored": True, "reason": "hard reject cannot be overridden",
                                        "actor": decision.actor})
        return finish("rejected")
    expected_role = packet.reviewer_role
    trace.append("human_decision", {"actor": decision.actor, "expected_role": expected_role,
                                    "approved": decision.approved, "request_info": decision.request_info,
                                    "note": decision.note})
    if decision.actor != expected_role:
        return finish("wrong_reviewer")
    if decision.request_info:
        return finish("info_requested")
    if not decision.approved:
        return finish("denied")
    if not packet.approved_snapshot:
        return finish("cannot_book_unverified_cost")

    world = MockWorld(case.world)
    tools = ToolBox(world, FactStore(), trace)
    req = case.request
    raw = tools.book("order_1", req.offer_id, req.hotel_id, req.nights)
    if raw is None:
        return finish("booking_failed")
    booking = Booking.model_validate(raw)
    post = post_check(policy, packet.approved_snapshot, booking)
    trace.append("post_gate", post.model_dump())
    if post.ok:
        return finish("booked", post, booking.booking_id)
    tools.void("void_1", booking.booking_id)
    return finish("voided_escalated", post, booking.booking_id)


Decider = Callable[[ApprovalPacket], Decision]


def auto_decider(approve: bool = True) -> Decider:
    def decide(p: ApprovalPacket) -> Decision:
        return Decision(approved=approve, actor=p.reviewer_role or "approver", note="automated eval decision")
    return decide


def run_case(case: Case, provider: Provider, policy: Policy, runs_dir: Path = DEFAULT_RUNS,
             decider: Decider | None = None, run_id: str | None = None) -> RunOutcome:
    out = prepare(case, provider, policy, runs_dir, run_id)
    if out.verdict == Verdict.reject or decider is None:
        return out
    status, post, booking_id = complete(out.run_dir, decider(out.packet), policy)
    out.status, out.post, out.booking_id = status, post, booking_id
    return out


def packet_json(packet: ApprovalPacket) -> str:
    return json.dumps(json.loads(packet.model_dump_json()), indent=2)
