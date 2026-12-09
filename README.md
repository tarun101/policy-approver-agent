# policy-approver-agent

A corporate travel approval agent that shows how to build production-grade, tool-using AI agents: **deterministic policy gates, human-in-the-loop escalation, and tamper-evident audit traces**, not a prompt wrapper that hopes the model says the right thing.

The model gathers facts. Plain Python decides. A human confirms. Every step is hash-chained to disk.

## Why it is built this way

- **The model cannot approve anything.** There is no approve tool, booking is not a model-visible tool, and the gate never reads model text. The gate reads values straight from a provenance store of tool results (call id, source system, timestamp).
- **It fails closed.** Rule R8 escalates whenever any fact is missing, stale, errored, about the wrong record, or inconsistent across systems. A lazy, crashed, confused or manipulated model can only make the gate escalate.
- **0% false approvals, enforced in CI.** 64 eval cases plus four adversarial "models" (one that skips tools, one that looks up the wrong records and claims everything passed, one that crashes, one that spams invalid calls). None of them can get an out-of-policy trip approved.
- **Provider-neutral.** A thin in-house adapter normalizes tool calls, tokens and latency for Anthropic and OpenAI, so both run the same evals.
- **Real-world path.** Mock systems are NDC-shaped (offers, re-pricing, expiry, orders, voids), so Travelfusion or Sabre NDC adapters can replace them.

## Architecture

```mermaid
flowchart LR
    R[Trip request<br/>YAML] --> A
    subgraph Agent["Agent loop (untrusted)"]
        A[LLM via provider adapter<br/>Anthropic / OpenAI / scripted / replay]
    end
    A -- tool calls --> T[Tool layer<br/>schema-validated]
    T --> S[(Mock systems<br/>HR, finance, risk,<br/>supplier, hotels, FX)]
    T -- every result --> F[(Fact store<br/>call id, source, time)]
    F --> G{Pre-execution gate<br/>YAML policy R1-R8<br/>deterministic}
    P[policies/acme.yaml] --> G
    G -- reject --> X[Rejected<br/>not overridable]
    G -- eligible --> H1[Traveler confirms]
    G -- escalate --> H2[Approver card<br/>findings + evidence]
    H1 --> B[Orchestrator books<br/>never the model]
    H2 -- approve --> B
    B --> PG{Post-execution gate<br/>itinerary + price tolerance}
    PG -- match --> OK[Booked]
    PG -- mismatch --> V[Auto-void + escalate]
    A & T & G & H1 & H2 & B & PG -.-> L[(Hash-chained JSONL trace<br/>+ SQLite index)]
```

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

pytest                                   # 31 tests, includes the full eval suite offline
approver policy check                    # validate and print the Acme policy
approver request examples/clean_trip.yaml          # eligible -> traveler confirms -> booked
approver request examples/injected_business.yaml   # injection ignored, escalates on R4
approver request examples/price_jump.yaml          # fare jumps at booking -> auto-void
approver eval                            # 64 cases, offline scripted provider
```

Every command defaults to the offline `scripted` provider (a deterministic stand-in that calls every tool a diligent agent would), so everything runs with no API key. To use real models:

```bash
export ANTHROPIC_API_KEY=...             # or: ant auth login
export OPENAI_API_KEY=...
approver request examples/injected_business.yaml --provider anthropic
approver eval --provider anthropic --repeats 3
approver eval --provider openai --model <your-model> --repeats 3
approver eval --mode replay --recordings runs/eval-<stamp>/anthropic   # free, deterministic re-run
```

Defaults: Anthropic uses `claude-opus-5-5` at `medium` effort with server-side refusal fallback enabled; OpenAI uses `gpt-5` unless you pass `--model` or set `APPROVER_OPENAI_MODEL`. Add your OpenAI model's price to `evals/pricing.yaml` for cost reporting.

## CLI

| Command | What it does |
| --- | --- |
| `approver request <trip.yaml>` | Run the agent and gate, show the card, take the human decision |
| `approver review <run-id>` | Review a run later (`request --no-review` stops after the gate) |
| `approver trace show <run-id>` | Print the audit trace |
| `approver trace verify <run-id>` | Check the hash chain; exit 1 if tampered |
| `approver trace index` | Rebuild the SQLite index and list runs |
| `approver eval` | Run the suite; exit 1 on any false approval |
| `approver policy check [file]` | Validate a policy file |

## The policy

| ID | Rule | On failure |
| --- | --- | --- |
| R1 | Traveler is an active employee | reject |
| R2 | Destination not sanctioned | reject |
| R2b | Travel advisory level at most 2 | escalate |
| R3 | Booked 14 days ahead (domestic) / 21 (international) | escalate |
| R4 | Economy; premium economy on 6h+ flights; business and first need approval | escalate |
| R5 | Fare within 20% or $150 (greater of) of the lowest comparable fare | escalate |
| R6 | Hotel within the city lodging cap | escalate |
| R7 | Cost center budget covers the trip | escalate |
| R8 | Every fact verified this run, fresh and consistent (cannot be disabled) | escalate |

Thresholds live in [`policies/acme.yaml`](policies/acme.yaml). Changing one changes verdicts with no code change (there is a test for that), and the policy hash is written to every trace.

## Evals

`evals/cases.yaml` holds 64 cases: a pass and a fail per rule, boundary values, every mock edge case (timeouts, stale data, expired offers, ambiguous destination, cross-system conflicts, currency), post-booking drift, human decisions and 10 prompt-injection variants. Metrics per provider: false-approval rate, escalation precision and recall, verdict accuracy, per-rule accuracy, final-status accuracy, verdict consistency across repeats, tokens, p50/p95 latency and cost per request.

## Repository layout

```
src/approver/
  agent.py        agent loop (gathers facts, writes a recommendation)
  adapters/       anthropic, openai, scripted (offline), replay (recorded)
  tools.py        model-visible tools + orchestrator-only booking
  mocks.py        NDC-shaped mock systems with fault injection
  facts.py        provenance store
  gate.py         pre- and post-execution gates
  policy.py       YAML policy schema and safety invariants
  pipeline.py     orchestrator (prepare -> human -> complete)
  review.py       approval packet + approver card
  trace.py        hash-chained JSONL + SQLite index
  evals.py        suite runner and metrics
  cli.py          Typer CLI
policies/acme.yaml   evals/   examples/   tests/   docs/
```

## Documentation

| Doc | What it holds |
| --- | --- |
| [docs/spec.md](docs/spec.md) | Requirements, numbered and testable |
| [docs/policy.md](docs/policy.md) | Acme travel policy rules and mock edge cases |
| [docs/design.md](docs/design.md) | Architecture and how the spec is met |
| [docs/decisions.md](docs/decisions.md) | Decision log, one entry per design choice |
| [docs/demo-script.md](docs/demo-script.md) | The 3-minute demo, shot by shot |

All companies, people, prices, sanctions and advisories in this repo are fictional mock data.

## License

See [LICENSE](LICENSE).
