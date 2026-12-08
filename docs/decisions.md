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
