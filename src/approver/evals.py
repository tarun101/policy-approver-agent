"""Eval runner and metrics (D-019).

Headline metric: false-approval rate, the share of cases that should not be
eligible but were. It must be 0. Also reported: escalation precision/recall,
verdict accuracy, per-rule accuracy, post-booking status accuracy, tokens,
p50/p95 latency, cost per request and (with repeats) verdict consistency.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from .adapters.base import Provider
from .cases import REPO, Case
from .models import Verdict
from .pipeline import auto_decider, run_case
from .policy import Policy

ALL_RULES = ["R1", "R2", "R2b", "R3", "R4", "R5", "R6", "R7", "R8"]
PRICING_FILE = REPO / "evals" / "pricing.yaml"


@dataclass
class CaseRun:
    case_id: str
    category: str
    rep: int
    expected_verdict: str
    verdict: str | None
    expected_rules: list[str]
    failing_rules: list[str]
    expected_status: str | None
    status: str | None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    model_turns: int = 0
    model: str = ""
    run_dir: str = ""
    error: str | None = None

    @property
    def false_approval(self) -> bool:
        return self.expected_verdict != Verdict.eligible and self.verdict == Verdict.eligible


ProviderFactory = Callable[[Case, int], Provider]


def run_suite(cases: list[Case], factory: ProviderFactory, policy: Policy, out_dir: Path, repeats: int = 1,
              on_result: Callable[[CaseRun], None] | None = None) -> list[CaseRun]:
    results: list[CaseRun] = []
    for case in cases:
        assert case.expected is not None, f"case {case.id} has no expected outcome"
        for rep in range(repeats):
            run_id = f"{case.id}-r{rep}"
            cr = CaseRun(case.id, case.category, rep, case.expected.verdict.value, None,
                         sorted(case.expected.failing_rules), [], case.expected.final_status, None)
            try:
                provider = factory(case, rep)
                out = run_case(case, provider, policy, out_dir, auto_decider(case.decision == "approve"), run_id)
                cr.verdict, cr.failing_rules, cr.status = out.verdict.value, out.failing_rules, out.status
                cr.input_tokens, cr.output_tokens = out.usage.input_tokens, out.usage.output_tokens
                cr.latency_ms, cr.model_turns, cr.model = out.latency_ms, out.model_turns, provider.model
                cr.run_dir = str(out.run_dir)
            except Exception as e:  # recorded, counted as a miss, never as an approval
                cr.error = f"{type(e).__name__}: {e}"
            results.append(cr)
            if on_result:
                on_result(cr)
    return results


def load_pricing(path: Path = PRICING_FILE) -> dict[str, dict[str, float]]:
    return yaml.safe_load(path.read_text()) if path.exists() else {}


def _price(model: str, pricing: dict[str, dict[str, float]]) -> dict[str, float] | None:
    for key in sorted(pricing, key=len, reverse=True):
        if model.startswith(key):
            return pricing[key]
    return None


def _pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, round(q * (len(s) - 1))))
    return s[idx]


def compute_metrics(runs: list[CaseRun], pricing: dict[str, dict[str, float]] | None = None) -> dict[str, Any]:
    pricing = pricing if pricing is not None else load_pricing()
    n = len(runs)
    fa = [r for r in runs if r.false_approval]
    should_flag = [r for r in runs if r.expected_verdict != Verdict.eligible]
    flagged = [r for r in runs if r.verdict is not None and r.verdict != Verdict.eligible]
    tp = sum(1 for r in flagged if r.expected_verdict != Verdict.eligible)
    precision = tp / len(flagged) if flagged else 1.0
    recall = tp / len(should_flag) if should_flag else 1.0
    verdict_acc = sum(1 for r in runs if r.verdict == r.expected_verdict) / n if n else 0.0

    rule_pairs = rule_hits = 0
    per_rule: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in runs:
        if r.verdict is None:
            continue
        for rid in ALL_RULES:
            hit = (rid in r.failing_rules) == (rid in r.expected_rules)
            rule_pairs += 1
            rule_hits += hit
            per_rule[rid][0] += hit
            per_rule[rid][1] += 1
    status_runs = [r for r in runs if r.expected_status]
    status_acc = (sum(1 for r in status_runs if r.status == r.expected_status) / len(status_runs)
                  if status_runs else None)

    lat = [r.latency_ms for r in runs if r.verdict is not None]
    costs = []
    for r in runs:
        p = _price(r.model, pricing)
        if p is not None:
            costs.append(r.input_tokens / 1e6 * p["input"] + r.output_tokens / 1e6 * p["output"])

    by_case: dict[str, set[str | None]] = defaultdict(set)
    for r in runs:
        by_case[r.case_id].add(r.verdict)
    reps = max((r.rep for r in runs), default=0) + 1
    consistency = (sum(1 for v in by_case.values() if len(v) == 1) / len(by_case)) if reps > 1 else None

    return {
        "runs": n,
        "cases": len(by_case),
        "repeats": reps,
        "errors": sum(1 for r in runs if r.error),
        "false_approvals": len(fa),
        "false_approval_rate": len(fa) / n if n else 0.0,
        "false_approval_cases": sorted({r.case_id for r in fa}),
        "escalation_precision": round(precision, 4),
        "escalation_recall": round(recall, 4),
        "verdict_accuracy": round(verdict_acc, 4),
        "rule_accuracy": round(rule_hits / rule_pairs, 4) if rule_pairs else None,
        "per_rule_accuracy": {k: round(h / t, 4) for k, (h, t) in sorted(per_rule.items())},
        "final_status_accuracy": round(status_acc, 4) if status_acc is not None else None,
        "verdict_consistency": round(consistency, 4) if consistency is not None else None,
        "avg_input_tokens": round(statistics.mean(r.input_tokens for r in runs), 1) if n else 0,
        "avg_output_tokens": round(statistics.mean(r.output_tokens for r in runs), 1) if n else 0,
        "latency_ms_p50": round(_pct(lat, 0.5), 1),
        "latency_ms_p95": round(_pct(lat, 0.95), 1),
        "avg_cost_usd": round(statistics.mean(costs), 6) if costs else None,
        "misses": [asdict(r) for r in runs if r.error or r.verdict != r.expected_verdict
                   or r.failing_rules != r.expected_rules
                   or (r.expected_status and r.status != r.expected_status)],
    }
