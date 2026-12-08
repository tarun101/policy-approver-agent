# Design

Status: **draft.** Sections fill in as the interview settles them. Everything here traces back to [spec.md](spec.md) and [decisions.md](decisions.md).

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

- **Agent loop:** plans, calls tools, assembles a structured findings object. It cannot approve.
- **Provider adapter:** in-house interface `complete(messages, tools) -> Turn` returning normalized tool calls, text, usage and latency; Anthropic and OpenAI implementations; a replay implementation serves recorded responses from traces (D-017, D-018).
- **Tools and supplier interfaces:** NDC-shaped (offer search, offer price/expiry, order create). Mock supplier in v1. _To be designed._
- **Fact store (provenance):** every tool result is saved as a `Fact` with call id, source system, timestamp, status and value. The gate reads only from here (D-013).
- **Pre-execution gate:** loads the YAML policy (D-011), evaluates R1–R8 against the fact store, returns a verdict (`eligible` / `escalate` / `reject`) with a per-rule result and evidence references. Precedence reject > escalate > eligible.
- **Escalation and human review:** builds a JSON approval packet (verdict, rule results with evidence, agent recommendation, Google Flights deep link) and renders it as an interactive `rich` CLI card. Travelers confirm eligible trips; approvers decide escalations (D-007, D-014).
- **Post-execution gate:** compares the supplier order to the approval: exact match on itinerary, cabin, dates, hotel; price within the policy tolerance; otherwise void and escalate (D-015).
- **Audit trace:** append-only JSONL per run, each event hash-chained to the previous one; SQLite index for list/show/verify (D-016).
- **Evals:** _to be designed._
- **CLI:** _to be designed._
