# Design

Status: **v1 implemented** on the mock systems. Code paths are named for each component. Everything here traces back to [spec.md](spec.md) and [decisions.md](decisions.md).

## Architecture (initial sketch)

```
Request ──> Agent loop ──tools──> External systems (HR, budget, risk, suppliers)
              │   ▲                         [mock in v1; NDC adapters later]
              │   └── Provider adapter (Anthropic | OpenAI)
              ▼
        Pre-execution gate (deterministic policy code)
              │
     eligible / escalate / reject
              │
        Human confirmation / approver review
              │
        Booking tool ──> Post-execution gate ──> done or flag
              │
  Every step ──> Audit trace (JSONL + SQLite)
```

## Components

- **Agent loop** (`agent.py`): calls tools and writes a short recommendation for the human. It cannot approve: there is no approve tool, booking is not exposed, and the gate ignores its text. Model errors are caught and the gate escalates on whatever is missing.
- **Provider adapter:** in-house interface `complete(messages, tools) -> Turn` returning normalized tool calls, text, usage and latency; Anthropic and OpenAI implementations; a replay implementation serves recorded responses from traces (D-017, D-018).
- **Tools** (`tools.py`): eight read-only, schema-validated tools (HR, budget, destination risk, offer re-price, lowest fare, hotel rate, lodging cap, FX). Every result becomes a `Fact`. Unknown tools and bad arguments are rejected and logged. `create_order` and `void_order` are orchestrator-only (D-022).
- **Mock systems** (`mocks.py`): NDC-shaped supplier (offers with expiry, re-pricing, orders, voids) plus HR, finance, risk, hotels, per-diem and FX, with fault injection (timeouts, stale data, booking drift, sold out).
- **Fact store (provenance):** every tool result is saved as a `Fact` with call id, source system, timestamp, status and value. The gate reads only from here (D-013).
- **Pre-execution gate:** loads the YAML policy (D-011), evaluates R1–R8 against the fact store, returns a verdict (`eligible` / `escalate` / `reject`) with a per-rule result and evidence references. Precedence reject > escalate > eligible.
- **Escalation and human review:** builds a JSON approval packet (verdict, rule results with evidence, agent recommendation, Google Flights deep link) and renders it as an interactive `rich` CLI card. Travelers confirm eligible trips; approvers decide escalations (D-007, D-014).
- **Post-execution gate:** compares the supplier order to the approval: exact match on itinerary, cabin, dates, hotel; price within the policy tolerance; otherwise void and escalate (D-015).
- **Audit trace:** append-only JSONL per run, each event hash-chained to the previous one; SQLite index for list/show/verify (D-016).
- **Evals** (`evals.py`, `evals/cases.yaml`): 64 cases; metrics per D-019. A deterministic `scripted` provider runs the suite offline in CI (D-023); adversarial stand-in models in `tests/test_evals.py` prove the fail-closed property.
- **CLI** (`cli.py`): commands per D-020.
- **Orchestrator** (`pipeline.py`): `prepare` (agent + gate + packet) and `complete` (human decision, booking, post-gate, void), so review can happen later in a separate process. Hard rejects cannot be overridden; a decision from the wrong role (approver vs traveler) is refused.
