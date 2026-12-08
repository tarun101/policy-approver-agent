# Open questions

Answered questions move to [decisions.md](decisions.md).

- **OQ-1 Human confirmation for eligible trips.** Does a fully compliant trip still need a human click before booking (the traveler confirms the itinerary), or can it auto-book with humans only on escalations?
- **OQ-2 Google Flights.** Google offers no official public flights API. Options: skip it, use it only as a manual reference link, or use a third-party scraping API (terms-of-service risk for a corporate product). Google's official Travel Impact Model API (flight CO2 estimates) is a legitimate alternative signal.
- **OQ-3 Hard rejects.** Should some violations (e.g. sanctioned destination) reject outright rather than escalate?
- **OQ-4 Policy rules.** The 5–8 Acme rules and their thresholds.
- **OQ-5 Mock systems and edge cases.**
- **OQ-6 Escalation UX:** CLI prompt, web page, Slack-style message?
- **OQ-7 Trace schema.**
- **OQ-8 Provider adapter interface.**
- **OQ-9 Eval dataset and metrics.**
- **OQ-10 CLI and demo script.**
