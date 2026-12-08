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
- **Provider adapter:** _to be designed._
- **Tools and supplier interfaces:** NDC-shaped (offer search, offer price/expiry, order create). Mock supplier in v1. _To be designed._
- **Pre-execution gate:** _to be designed (rule engine, inputs, verdict schema)._
- **Escalation and human review:** _to be designed._
- **Post-execution gate:** _to be designed._
- **Audit trace:** _to be designed._
- **Evals:** _to be designed._
- **CLI:** _to be designed._
