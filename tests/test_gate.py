from datetime import UTC, datetime, timedelta

from approver.facts import FactStore
from approver.gate import evaluate
from approver.models import Fact, FactStatus, RuleOutcome, TripRequest, Verdict

NOW = datetime(2026, 12, 9, 15, tzinfo=UTC)
REQ = TripRequest(request_id="T1", employee_id="E1", cost_center="CC", destination="Paris", offer_id="O1",
                  hotel_id="H1", nights=2, justification="x")


def facts(over=None):
    over = over or {}
    base = {
        ("employee", "E1"): {"found": True, "status": "active", "cost_center": "CC"},
        ("budget", "CC"): {"remaining_usd": 10000},
        ("destination", "Paris"): {"city": "Paris", "country": "FR", "code": "PAR", "sanctioned": False,
                                   "advisory_level": 1},
        ("offer", "O1"): {"offer_id": "O1", "origin": "IAD", "origin_country": "US", "destination_code": "PAR",
                          "destination_country": "FR", "depart_date": "2027-01-20", "return_date": "2027-01-25",
                          "cabin": "economy", "price": 900, "currency": "USD", "duration_hours": 8.0,
                          "flight_numbers": ["X1"], "valid": True, "expires_at": "2026-12-10T15:00:00+00:00"},
        ("lowest_fare", "IAD|PAR|2027-01-20|economy"): {"lowest_price": 850, "currency": "USD"},
        ("hotel", "H1"): {"hotel_id": "H1", "city": "Paris", "nightly_rate": 200, "currency": "USD", "nights": 2},
        ("lodging_cap", "Paris"): {"cap_usd": 300},
    }
    store = FactStore()
    for i, ((kind, subject), value) in enumerate(base.items()):
        if (kind, subject) in over:
            spec = over[(kind, subject)]
            if spec is None:
                continue
            store.add(Fact(kind=kind, subject=subject, source="t", call_id=f"c{i}", **spec))
            continue
        store.add(Fact(kind=kind, subject=subject, status=FactStatus.ok, value=value, source="t", call_id=f"c{i}",
                       observed_at=NOW))
    return store


def outcome(res, rule_id):
    return next(r.outcome for r in res.rules if r.rule_id == rule_id)


def test_all_verified_is_eligible(policy):
    res = evaluate(policy, REQ, facts(), NOW)
    assert res.verdict == Verdict.eligible
    assert res.approved_snapshot["total_usd"] == 1300


def test_missing_fact_fails_closed(policy):
    res = evaluate(policy, REQ, facts({("budget", "CC"): None}), NOW)
    assert res.verdict == Verdict.escalate
    assert outcome(res, "R7") == RuleOutcome.unverifiable
    assert outcome(res, "R8") == RuleOutcome.failed


def test_unverifiable_reject_rule_escalates_not_rejects(policy):
    res = evaluate(policy, REQ, facts({("employee", "E1"): {"status": FactStatus.error, "value": {},
                                                              "observed_at": NOW}}), NOW)
    assert res.verdict == Verdict.escalate


def test_reject_beats_escalate(policy):
    store = facts({("employee", "E1"): {"status": FactStatus.ok, "observed_at": NOW,
                                          "value": {"found": True, "status": "terminated", "cost_center": "CC"}}})
    store.add(Fact(kind="budget", subject="CC", status=FactStatus.ok, value={"remaining_usd": 1}, source="t",
                   call_id="b2", observed_at=NOW))
    res = evaluate(policy, REQ, store, NOW)
    assert res.verdict == Verdict.reject
    assert {"R1", "R7"} <= set(res.failing_rules)


def test_stale_fact_is_unusable(policy):
    old = NOW - timedelta(seconds=policy.rules.verified_facts.max_fact_age_seconds + 1)
    res = evaluate(policy, REQ, facts({("lodging_cap", "Paris"): {"status": FactStatus.ok, "observed_at": old,
                                                                    "value": {"cap_usd": 300}}}), NOW)
    assert outcome(res, "R6") == RuleOutcome.unverifiable
    assert "stale" in next(r.message for r in res.rules if r.rule_id == "R8")


def test_fact_about_wrong_subject_does_not_count(policy):
    # A model that looks up a different employee leaves this traveler unverified.
    store = facts({("employee", "E1"): None})
    store.add(Fact(kind="employee", subject="E2", status=FactStatus.ok, source="t", call_id="x",
                   observed_at=NOW, value={"found": True, "status": "active", "cost_center": "CC"}))
    res = evaluate(policy, REQ, store, NOW)
    assert res.verdict == Verdict.escalate
    assert outcome(res, "R1") == RuleOutcome.unverifiable
