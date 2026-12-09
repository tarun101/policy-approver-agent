"""Provenance store for tool results (D-013).

The gate reads facts from here and nowhere else. The model never transcribes a
value the gate depends on, so a hallucinated or injected number cannot reach a
verdict.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .models import Fact, FactStatus


class FactStore:
    def __init__(self) -> None:
        self._facts: list[Fact] = []

    def add(self, fact: Fact) -> None:
        self._facts.append(fact)

    def all(self) -> list[Fact]:
        return list(self._facts)

    def latest(self, kind: str, subject: str) -> Fact | None:
        for fact in reversed(self._facts):
            if fact.kind == kind and fact.subject == subject:
                return fact
        return None


class Lookup:
    """Fact access for one gate evaluation, tracking why facts were unusable."""

    def __init__(self, store: FactStore, now: datetime, max_age_seconds: int) -> None:
        self.store = store
        self.now = now
        self.max_age = timedelta(seconds=max_age_seconds)
        self.problems: list[str] = []  # human-readable R8 findings
        self.evidence: list[str] = []

    def usable(self, kind: str, subject: str) -> Fact | None:
        """Return the fact only if it exists, succeeded and is fresh. Record why not."""
        fact = self.store.latest(kind, subject)
        label = f"{kind}[{subject}]"
        if fact is None:
            self._problem(f"{label}: never verified by a tool call in this run")
            return None
        self.evidence.append(fact.call_id)
        if fact.status != FactStatus.ok:
            self._problem(f"{label}: {fact.status.value} from {fact.source}")
            return None
        if self.now - fact.observed_at > self.max_age:
            age = int((self.now - fact.observed_at).total_seconds())
            self._problem(f"{label}: stale ({age}s old, max {int(self.max_age.total_seconds())}s)")
            return None
        return fact

    def conflict(self, message: str) -> None:
        self._problem(f"conflict: {message}")

    def _problem(self, msg: str) -> None:
        if msg not in self.problems:
            self.problems.append(msg)
