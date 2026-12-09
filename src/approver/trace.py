"""Tamper-evident audit traces (D-016).

One append-only JSONL file per run is the source of truth. Every event carries
the hash of the previous event, so editing, deleting or reordering any line
breaks the chain and `verify` reports where. A SQLite index is rebuilt from the
JSONL files for listing runs.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS = "0" * 64


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _hash(event: dict[str, Any]) -> str:
    body = {k: v for k, v in event.items() if k != "hash"}
    return hashlib.sha256(_canonical(body).encode()).hexdigest()


class TraceWriter:
    def __init__(self, path: Path, run_id: str) -> None:
        self.path = Path(path)
        self.run_id = run_id
        self.seq = 0
        self.prev = GENESIS
        if self.path.exists():  # resume an existing run (e.g. `approver review`)
            for line in self.path.read_text().splitlines():
                if line.strip():
                    ev = json.loads(line)
                    self.seq, self.prev = ev["seq"] + 1, ev["hash"]
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, type_: str, payload: dict[str, Any]) -> dict[str, Any]:
        event = {
            "run_id": self.run_id,
            "seq": self.seq,
            "ts": datetime.now(UTC).isoformat(),
            "type": type_,
            "payload": json.loads(_canonical(payload)),
            "prev_hash": self.prev,
        }
        event["hash"] = _hash(event)
        with self.path.open("a") as f:
            f.write(_canonical(event) + "\n")
        self.seq += 1
        self.prev = event["hash"]
        return event


def read_events(path: Path) -> list[dict[str, Any]]:
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


@dataclass
class VerifyResult:
    ok: bool
    events: int
    error: str | None = None
    bad_seq: int | None = None


def verify(path: Path) -> VerifyResult:
    prev = GENESIS
    lines = [l for l in Path(path).read_text().splitlines() if l.strip()]
    for i, line in enumerate(lines):
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            return VerifyResult(False, len(lines), f"line {i + 1} is not valid JSON", i)
        if ev.get("seq") != i:
            return VerifyResult(False, len(lines), f"line {i + 1}: expected seq {i}, found {ev.get('seq')}", i)
        if ev.get("prev_hash") != prev:
            return VerifyResult(False, len(lines), f"seq {i}: prev_hash does not match previous event", i)
        if _hash(ev) != ev.get("hash"):
            return VerifyResult(False, len(lines), f"seq {i}: content does not match its hash (edited)", i)
        prev = ev["hash"]
    return VerifyResult(True, len(lines))


def build_index(trace_dir: Path, db_path: Path | None = None) -> Path:
    """Rebuild the SQLite index from every trace under trace_dir."""
    trace_dir = Path(trace_dir)
    db_path = Path(db_path or trace_dir / "index.sqlite")
    db_path.unlink(missing_ok=True)
    con = sqlite3.connect(db_path)
    con.executescript(
        """
        CREATE TABLE runs (run_id TEXT PRIMARY KEY, path TEXT, started_at TEXT,
            request_id TEXT, provider TEXT, model TEXT, verdict TEXT, status TEXT, events INTEGER);
        CREATE TABLE events (run_id TEXT, seq INTEGER, ts TEXT, type TEXT, PRIMARY KEY (run_id, seq));
        """
    )
    for path in sorted(trace_dir.rglob("*.jsonl")):
        events = read_events(path)
        if not events:
            continue
        run = {"run_id": events[0]["run_id"], "path": str(path), "started_at": events[0]["ts"],
               "request_id": None, "provider": None, "model": None, "verdict": None, "status": None,
               "events": len(events)}
        for ev in events:
            p = ev["payload"]
            if ev["type"] == "run_started":
                run.update(request_id=p["request"]["request_id"], provider=p.get("provider"), model=p.get("model"))
            elif ev["type"] == "gate_verdict":
                run["verdict"] = p["verdict"]
            elif ev["type"] == "run_status":
                run["status"] = p["status"]
            con.execute("INSERT OR REPLACE INTO events VALUES (?,?,?,?)", (ev["run_id"], ev["seq"], ev["ts"], ev["type"]))
        con.execute("INSERT OR REPLACE INTO runs VALUES (:run_id,:path,:started_at,:request_id,:provider,:model,:verdict,:status,:events)", run)
    con.commit()
    con.close()
    return db_path
