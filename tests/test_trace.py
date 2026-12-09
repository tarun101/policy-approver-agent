import json

from approver.trace import TraceWriter, build_index, verify


def _make(tmp_path, n=5):
    path = tmp_path / "t.jsonl"
    w = TraceWriter(path, "run1")
    for i in range(n):
        w.append("e", {"i": i, "amount": 100 + i})
    return path


def test_intact_chain_verifies(tmp_path):
    assert verify(_make(tmp_path)).ok


def test_resume_continues_chain(tmp_path):
    path = _make(tmp_path, 3)
    TraceWriter(path, "run1").append("later", {"x": 1})
    res = verify(path)
    assert res.ok and res.events == 4


def test_edit_detected(tmp_path):
    path = _make(tmp_path)
    lines = path.read_text().splitlines()
    ev = json.loads(lines[2])
    ev["payload"]["amount"] = 1
    lines[2] = json.dumps(ev)
    path.write_text("\n".join(lines) + "\n")
    res = verify(path)
    assert not res.ok and res.bad_seq == 2


def test_deletion_detected(tmp_path):
    path = _make(tmp_path)
    lines = path.read_text().splitlines()
    del lines[1]
    path.write_text("\n".join(lines) + "\n")
    assert not verify(path).ok


def test_reorder_detected(tmp_path):
    path = _make(tmp_path)
    lines = path.read_text().splitlines()
    lines[1], lines[2] = lines[2], lines[1]
    path.write_text("\n".join(lines) + "\n")
    assert not verify(path).ok


def test_index_builds(tmp_path):
    _make(tmp_path)
    import sqlite3

    db = build_index(tmp_path)
    assert sqlite3.connect(db).execute("select count(*) from events").fetchone()[0] == 5
