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
- **Open:** Whether `eligible` trips also need a human click before booking (see open-questions.md, OQ-1).
