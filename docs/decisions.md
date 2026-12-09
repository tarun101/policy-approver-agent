# Decision log

One entry per design decision, newest last. Format: context, decision, consequences.

## D-001 Audience: AI labs and agent platforms (2026-12-08)
- **Context:** The project is a portfolio piece for Solutions Engineer roles.
- **Decision:** Optimize for reviewers at AI labs and agent-platform companies. Evals, tool safety, guardrails and provider neutrality get top billing.
- **Consequences:** The eval suite and gate design are first-class deliverables, not afterthoughts.

## D-002 Domain: corporate travel booking approval (2026-12-08)
- **Context:** Options were corporate travel/expense or regulated data-access approval.
- **Decision:** Corporate travel booking approval.
- **Consequences:** Realistic external systems to mock (fares, HR, budgets, risk lists) and an approval decision any reviewer grasps quickly.

## D-003 Unit of work: a single pre-trip request (2026-12-08)
- **Decision:** Each request is one trip (flight + hotel, cost estimate, justification), approved before money is spent. No expense reports.

## D-004 Fictional company, no employer references (2026-12-08)
- **Decision:** Policies belong to "Acme Corp". The repo is the author's own work with no employer names.

## D-005 Real product path via supplier interfaces (2026-12-08)
- **Context:** The author wants this to become deployable by a corporation.
- **Decision:** Start with mocks, but put search and booking behind supplier interfaces so Travelfusion NDC and Sabre NDC can be added; Google Flights is a desired fare reference.
- **Consequences:** Supplier interfaces must model NDC concepts (offers, offer expiry, orders) from day one.

## D-006 Agent books, with a human in the loop (2026-12-08)
- **Decision:** After the gate, the agent books via a supplier tool, but only after a human confirms. A post-execution gate checks the booking against the approval.
- **Resolved by D-007.**

## D-007 Every booking needs a human confirmation (2026-12-08)
- **Context:** OQ-1, whether compliant trips auto-book.
- **Decision:** Yes, every booking needs a human click. For `eligible` trips the traveler confirms the exact itinerary and price; no manager is needed. Escalations go to an approver.
- **Consequences:** "Auto-approve" means "no manager approval needed", never "no human". A per-company setting to allow true auto-booking may come later.

## D-008 Google Flights as an approver deep link only (2026-12-08)
- **Context:** OQ-2. Google has no official public flights API; only third-party scrapers exist, with terms-of-service risk.
- **Decision:** v1 shows the approver a "compare on Google Flights" deep link for the same search. Nothing scraped enters the decision path. An optional, off-by-default scraper-backed fare-benchmark adapter may come later.

## D-009 Three-way verdict with hard rejects (2026-12-08)
- **Context:** OQ-3.
- **Decision:** Verdicts are `eligible`, `escalate`, `reject`. A small set of hard violations (e.g. sanctioned destination, traveler not an active employee) rejects outright; it cannot be overridden in the tool and the reason is logged.
- **v2:** The corporation's travel manager can define and edit the rules, hard-reject rules included, in a policy file the system reads.

## D-010 Acme policy: eight rules (2026-12-08)
- **Decision:** Adopt rules R1–R8 as listed in [policy.md](policy.md): active employee and sanctions reject; advisory, advance booking, cabin, fare reasonableness, hotel cap and budget escalate; R8 fails closed on any unverified, stale or errored fact.

## D-011 Declarative YAML policy (2026-12-08)
- **Decision:** Rules live in a YAML policy file, validated by pydantic and evaluated by deterministic Python. The policy version and content hash go into every trace.
- **Consequences:** Thresholds change without code changes (evals will show this), and the v2 travel-manager editing (D-009) has a natural home.

## D-012 Mock edge cases (2026-12-08)
- **Decision:** Mocks include price drift, offer expiry, HR timeout, conflicting HR/budget data, ambiguous destination, non-USD fare, and a prompt injection in the justification. See [policy.md](policy.md).

## D-013 Gate reads facts from a provenance store, not model text (2026-12-08)
- **Context:** OQ-12.
- **Decision:** Every tool result is stored with its call id, source system and timestamp. The gate reads values directly from that store. The model only chooses which tools to call and writes the recommendation text for humans.
- **Consequences:** A hallucinated or injected value cannot reach a verdict. R8 is checked against the store (was the fact fetched in this run, is it fresh, did the call succeed).

## D-014 Approver UX v1: rich CLI card + JSON approval packet (2026-12-08)
- **Context:** OQ-6.
- **Decision:** An interactive `rich` CLI card shows the verdict, each rule with evidence, the agent's recommendation and the Google Flights link, with approve, deny or request-info. The same content is saved as a JSON approval packet.
- **Consequences:** A web page or Slack front end can be added later from the packet without touching the gate. A browser view for the demo is a day-6 stretch.

## D-015 Post-execution gate: exact itinerary, small price tolerance, auto-void (2026-12-08)
- **Context:** OQ-13.
- **Decision:** Flights, dates, cabin and hotel must match the approval exactly. Price may rise by a configurable tolerance (default $25 or 2%, in the policy YAML). Anything beyond is voided through the supplier's void call and escalated.

## D-016 Tamper-evident JSONL traces with a SQLite index (2026-12-08)
- **Context:** OQ-7.
- **Decision:** One append-only JSONL file per run is the source of truth. Each event (model call, tool call, fact stored, gate verdict, human decision, booking, void) includes the previous event's hash. A SQLite index is built from the JSONL for list, show and verify.

## D-017 Thin in-house provider adapter (2026-12-08)
- **Context:** OQ-8.
- **Decision:** One interface takes messages and tool schemas and returns normalized tool calls, text, token usage and latency. Anthropic and OpenAI implementations. No LiteLLM-style library.

## D-018 Live and replay eval modes (2026-12-08)
- **Decision:** Live mode calls real models and measures tokens and latency. Replay mode reuses recorded model responses from traces so the full suite runs free and deterministically in GitHub Actions on every push.

## D-019 Eval suite (2026-12-09)
- **Context:** OQ-9.
- **Decision:** About 60 synthetic YAML cases, each with a request, mock world state, expected verdict and expected failing rules. Coverage: a pass and a fail per rule, every edge case, about 10 prompt-injection variants. Metrics per provider: false-approval rate (CI fails above 0), escalation precision and recall, verdict accuracy, per-rule accuracy, tokens, p50/p95 latency, cost per request. Live runs repeat each case 3 times.

## D-020 CLI (2026-12-09)
- **Context:** OQ-10.
- **Decision:** Typer CLI: `approver request`, `approver review`, `approver trace show|verify`, `approver eval`, `approver policy check`.

## D-021 Demo and diagram (2026-12-09)
- **Decision:** 3-minute demo: intro (15s), clean trip books (30s), injected business-class request escalates and is denied (60s), fare jump auto-voids (30s), evals on both providers plus a tampered trace failing verify (45s). Architecture diagram is Mermaid in the README.

## D-022 Booking is orchestrator-only (2026-12-09)
- **Context:** Implementing SPEC-3.5.
- **Decision:** `create_order` and `void_order` are never offered to the model. The orchestrator calls them only after a recorded human approval, and the post-execution gate runs on the result.
- **Consequences:** No prompt, injected or otherwise, can cause a booking. The model's job is limited to gathering facts.

## D-023 Offline scripted provider for CI and demos (2026-12-09)
- **Context:** Replay needs recordings from a live run, and CI should not need API keys.
- **Decision:** A deterministic `scripted` provider calls every tool a diligent agent would. It is the default provider, runs the full suite in CI, and is the baseline the real models are compared against. Replay mode re-runs recorded live traces.
