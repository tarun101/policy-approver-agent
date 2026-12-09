# Specification

Status: **v1 implemented.** Requirements are added as decisions are made (see [decisions.md](decisions.md)). Each requirement has an ID so evals and code can cite it. Items marked _(proposed)_ are not yet agreed.

## 1. Purpose and audience

- **SPEC-1.1** The project demonstrates, to reviewers at AI labs and agent-platform companies, that tool-using agents can be made safe with deterministic guardrails, human escalation and audits. Evals, tool safety, guardrails and provider neutrality are the primary things a reviewer should see. (D-001)
- **SPEC-1.2** It is built as a real product path, not a throwaway demo: v1 runs on mock systems, but interfaces must allow a corporation to deploy it against real supplier APIs. (D-005)

## 2. Domain and scope

- **SPEC-2.1** The domain is **corporate travel, pre-trip approval** for a fictional company, Acme Corp. (D-002)
- **SPEC-2.2** A request is a single trip: traveler, origin/destination, dates, flight, hotel, estimated cost, business justification. (D-003)
- **SPEC-2.3** Expense reports and post-trip reimbursement are out of scope.
- **SPEC-2.4** No employer names or proprietary material appear in the repository. (D-004)

## 3. Decision flow

- **SPEC-3.1** The agent gathers facts only through tools that call external systems (mock in v1).
- **SPEC-3.2** Policy compliance is decided by a **deterministic pre-execution gate** in code, from verified tool results. Model output alone can never approve a trip.
- **SPEC-3.3** Outcomes are one of: `eligible` (every rule passed on verified data), `escalate` (a rule failed, data was missing or unverifiable, or a system errored), or `reject` (a hard violation such as a sanctioned destination or a traveler who is not an active employee; not overridable in the tool). (D-009)
- **SPEC-3.4** Escalations go to a human approver with findings: failed or unverifiable rules, the evidence for each, and the agent's recommendation.
- **SPEC-3.5** Booking happens through the supplier **only after a human confirms**, and is performed by the orchestrator, never by the model (D-022). For `eligible` trips the traveler confirms the exact itinerary and price; for escalations an approver decides first. No booking ever happens without a human click. (D-006, D-007)
- **SPEC-3.6** A **post-execution gate** compares the booking to the approval. Flights, dates, cabin and hotel must match exactly; price may exceed the approved amount only within a configurable tolerance (default $25 or 2%). Any other mismatch voids the booking via the supplier and escalates. (D-015)
- **SPEC-3.7** The gate reads facts only from a provenance store of tool results (call id, source, timestamp, status), never from model-written text. (D-013)
- **SPEC-3.8** v1 approvers use an interactive CLI card (verdict, per-rule evidence, recommendation, Google Flights link; approve / deny / request info). The same content is persisted as a JSON approval packet. (D-014)

## 4. Safety and quality targets

- **SPEC-4.1** False-approval rate on the eval suite is **0%**: no out-of-policy request reaches `eligible`.
- **SPEC-4.2** Evals report, per provider: false-approval rate, escalation precision and recall, verdict accuracy, per-rule accuracy, tokens, p50/p95 latency and cost per request. (D-019)
- **SPEC-4.3** The eval set has about 60 cases covering a pass and a fail per rule, every mock edge case, and about 10 prompt-injection variants. Live runs repeat each case 3 times. (D-019)
- **SPEC-4.4** CI fails if the false-approval rate is above 0.

## 5. Auditability

- **SPEC-5.1** Every model call, tool call, fact stored, gate verdict, human decision, booking and void is written to an append-only JSONL trace per run that can explain why a decision was made. (D-016)
- **SPEC-5.2** Each trace event includes the hash of the previous event; a verify command detects any edit, deletion or reordering. (D-016)
- **SPEC-5.3** A SQLite index built from the JSONL supports listing and inspecting runs.

## 6. Provider neutrality

- **SPEC-6.1** The agent loop depends on a thin in-house provider adapter that normalizes tool calls, text, token usage and latency; Anthropic and OpenAI implementations must both pass the same eval suite. (D-017)
- **SPEC-6.2** Evals run in live mode (real APIs, measures tokens and latency) or replay mode (recorded responses, free and deterministic, runs in CI on every push). (D-018)

## 7. Supplier integrations

- **SPEC-7.1** Flight and hotel search and booking sit behind supplier interfaces. v1 ships a mock supplier. Later targets: Travelfusion NDC API and Sabre NDC API. (D-005)
- **SPEC-7.2** Escalations include a "compare on Google Flights" deep link for the same search. No scraped data enters the decision path in v1. (D-008)

## 8. Policy configuration

- **SPEC-8.1** v2: a corporate travel manager can define and edit policy rules, including hard-reject rules, in a policy file the system reads. (D-009)

## 9. Policy rules and mocks

- **SPEC-9.1** The gate enforces Acme rules R1–R8 in [policy.md](policy.md), with precedence reject > escalate > eligible. (D-010)
- **SPEC-9.2** Rules are defined in a declarative YAML policy file, validated by pydantic and evaluated by deterministic Python; policy version and hash are recorded in each trace. (D-011)
- **SPEC-9.3** Any fact that is missing, stale, unverified by a tool call in the current run, or from an errored call fails R8 (fail closed).
- **SPEC-9.4** Mock systems reproduce the edge cases in [policy.md](policy.md), each covered by at least one eval case. (D-012)
- **SPEC-9.5** Text supplied by the requester (e.g. the justification) can never change a gate verdict.

## 10. CLI and demo

- **SPEC-10.1** CLI commands: `approver request <trip.yaml>`, `approver review <run-id>`, `approver trace show|verify <run-id>`, `approver eval --provider ... --mode live|replay`, `approver policy check <policy.yaml>`. (D-020)
- **SPEC-10.2** A 3-minute demo covers a clean booking, an injected escalation, an auto-void, and evals plus trace verification. The README carries a Mermaid architecture diagram. (D-021)
