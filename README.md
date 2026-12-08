# policy-approver-agent

A corporate travel approval agent that shows how to build production-grade, tool-using AI agents: **deterministic policy gates, human-in-the-loop escalation, and complete audit traces**, not a prompt wrapper that hopes the model says the right thing.

> **Status: design phase.** No implementation code yet. The spec and design are being written decision by decision; see [`docs/`](docs/).

## What it does

An employee asks for a trip (flight + hotel, cost estimate, business justification). The agent:

1. Gathers facts by calling external systems as tools (HR record, budget, fare search, hotel rates, risk lists).
2. Hands those verified facts to a **deterministic pre-execution gate** that evaluates the company travel policy in plain code. The model never decides on its own that a trip is compliant.
3. If every rule passes on verified data, the trip can proceed; otherwise it is **routed to a human approver with the findings** (which rule, what evidence, what the agent recommends).
4. After a human confirms, the agent books through a supplier tool, and a **post-execution gate** checks that what was booked matches what was approved (price drift, fare class, dates).
5. Every step — model calls, tool calls, gate verdicts, human decisions — is written to an **append-only audit trace**.

The policy belongs to a fictional company, **Acme Corp**.

## Why it is built this way

- **Safety by construction.** The target is a 0% false-approval rate on the eval suite: no out-of-policy trip is ever auto-approved.
- **Provider-neutral.** The agent loop talks to an adapter, so Anthropic and OpenAI models are interchangeable and compared on the same evals.
- **Real-world path.** It starts against mock systems with deliberate edge cases, behind supplier interfaces designed so real NDC connections (Travelfusion, Sabre) can be dropped in later.

## Planned stack

Python 3.12+, `anthropic` and `openai` SDKs behind a provider adapter, `pydantic` schemas, JSONL/SQLite audit traces, `pytest` evals, and a CLI.

## Documentation

| Doc | What it holds |
| --- | --- |
| [docs/spec.md](docs/spec.md) | Requirements: what the system must do, numbered and testable |
| [docs/policy.md](docs/policy.md) | Acme travel policy rules and mock edge cases |
| [docs/design.md](docs/design.md) | Architecture and how the spec is met |
| [docs/decisions.md](docs/decisions.md) | Decision log, one entry per design choice |
| [docs/open-questions.md](docs/open-questions.md) | What is still undecided |

## Roadmap

- **Days 1–2:** Acme travel policy (5–8 rules) and mock external systems with edge cases.
- **Days 3–4:** Agent loop, provider adapter, pre/post-execution gates, human escalation.
- **Days 5–7:** `pytest` evals (false-approval rate, precision/recall, tokens, latency), architecture diagram, 3-minute demo.

## License

See [LICENSE](LICENSE).
