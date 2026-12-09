from pathlib import Path

import pytest
import yaml

from approver.adapters.scripted import ScriptedProvider
from approver.models import Verdict
from approver.pipeline import prepare
from approver.policy import DEFAULT_POLICY, load_policy


def _write(tmp_path: Path, mutate) -> Path:
    data = yaml.safe_load(DEFAULT_POLICY.read_text())
    mutate(data)
    p = tmp_path / "policy.yaml"
    p.write_text(yaml.safe_dump(data))
    return p


def test_default_policy_loads(policy):
    assert policy.policy_id == "acme-travel"
    assert policy.content_hash.startswith("sha256:")


def test_r8_cannot_be_disabled(tmp_path):
    p = _write(tmp_path, lambda d: d["rules"]["verified_facts"].update(enabled=False))
    with pytest.raises(ValueError, match="cannot be disabled"):
        load_policy(p)


def test_unknown_keys_rejected(tmp_path):
    p = _write(tmp_path, lambda d: d["rules"]["budget"].update(typo_param=1))
    with pytest.raises(ValueError):
        load_policy(p)


def test_threshold_change_in_yaml_changes_verdict_without_code(tmp_path, case_by_id):
    case = case_by_id["r5_at_limit"]
    assert prepare(case, ScriptedProvider(), load_policy(), tmp_path / "a").verdict == Verdict.eligible

    def tighten(d):
        d["rules"]["fare_reasonableness"].update(max_over_pct=10, max_over_abs=100)

    strict = load_policy(_write(tmp_path, tighten))
    out = prepare(case, ScriptedProvider(), strict, tmp_path / "b")
    assert out.verdict == Verdict.escalate and out.failing_rules == ["R5"]
    assert strict.content_hash != load_policy().content_hash
