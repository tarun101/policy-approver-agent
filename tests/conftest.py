from pathlib import Path

import pytest

from approver.cases import load_cases
from approver.policy import load_policy

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def policy():
    return load_policy()


@pytest.fixture(scope="session")
def cases():
    return load_cases(REPO / "evals" / "cases.yaml")


@pytest.fixture
def case_by_id(cases):
    return {c.id: c for c in cases}
