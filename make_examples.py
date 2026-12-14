#!/usr/bin/env python3
"""Build synthetic ticket exports in memory, optionally save to a NEW directory."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sqlite3

FILES = ("request.json", "receipts.json", "confirmations.json")
BASE = dict(environment="test-1", build="stack-7", contract="tickets-v1", replica="sandbox-A",
            operation_id="create-17", business_key="op-17",
            payload_sha256=hashlib.sha256(b"synthetic:ticket:17").hexdigest())


def samples():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE tickets (
        business_key TEXT PRIMARY KEY, payload_sha256 TEXT NOT NULL, commit_id TEXT UNIQUE,
        object_id TEXT UNIQUE, receipt_id TEXT UNIQUE)""")
    db.execute("INSERT INTO tickets VALUES (?, ?, 'C-17','T-17','R-17')",
               (BASE["business_key"], BASE["payload_sha256"]))
    db.commit()  # Server committed. The client does not see the first response.
    original = dict(db.execute("SELECT * FROM tickets WHERE business_key=?",
                               (BASE["business_key"],)).fetchone())
    count_before = db.total_changes
    # Recovery uses the same business key, but a new invocation ID and no INSERT.
    db.execute("PRAGMA query_only=ON")
    recovered = dict(db.execute("SELECT * FROM tickets WHERE business_key=?",
                                (BASE["business_key"],)).fetchone())
    state = {"initial_writes": count_before, "recovery_writes": db.total_changes - count_before,
             "objects_after": db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0],
             "same_row": original == recovered, "synthetic_only": True}
    db.close()
    req = [dict(BASE, attempt_id="A1", action="write", outcome="timeout"),
           dict(BASE, attempt_id="A2", action="readback", outcome="replied")]
    rec = [{**BASE, **original, "attempt_id": "A1", "kind": "commit"},
           {**BASE, **recovered, "attempt_id": "A2", "kind": "readback"}]
    ack = [{**BASE, **recovered, "attempt_id": "A2", "state": "confirmed"}]

    def envelope(*rows):
        return {name: {"schema": "receipt-check/v1", "records": copy.deepcopy(data)}
                for name, data in zip(FILES, rows)}

    cases = {
        "lost-reply": envelope(req, rec, ack),
        "same-ticket-repeat": envelope(req, rec + [rec[0]], ack),
        "unknown": envelope(req[:1], [], []),
        "wrong-ticket": envelope(req, rec, [dict(ack[0], object_id="T-18")]),
        "double-commit": envelope(req + [dict(req[0], attempt_id="A3", outcome="replied")],
                                  rec + [dict(rec[0], attempt_id="A3", object_id="T-18",
                                              receipt_id="R-18", commit_id="C-18")], ack),
        "mixed-environment": envelope(req, rec, [dict(ack[0], environment="test-2")]),
        "mixed-build": envelope(req, rec, [dict(ack[0], build="stack-8")]),
    }
    # All altered records model contradictory exports, not actual writes by the checker.
    return cases, state


def write(directory, docs):
    directory.mkdir(mode=0o700)
    for name, value in docs.items():
        (directory / name).write_bytes((json.dumps(value, indent=2, sort_keys=True) + "\n").encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_directory", type=Path)
    out = parser.parse_args().new_directory
    exports, result = samples()
    out.mkdir(mode=0o700)
    for label, docs in exports.items():
        write(out / label, docs)
    print(json.dumps({"sqlite": result, "examples": sorted(exports)}, sort_keys=True))
