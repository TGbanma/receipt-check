#!/usr/bin/env python3
"""Black-box regression tests. Emits JSON Lines; all test material is synthetic."""
import copy
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
F = ("request.json", "receipts.json", "confirmations.json")
SCHEMA = ("consistent", "missing", "malformed", "conflict")
GEN = runpy.run_path(str(ROOT / "make_examples.py"))
EXAMPLES, STATE = GEN["samples"]()
CASES = []


def setup():
    for label, code, diagnosis in [
            ("lost-reply", 0, None), ("same-ticket-repeat", 0, None),
            ("unknown", 1, "NO_COMMIT"), ("wrong-ticket", 3, "OBJECT_ID_MISMATCH"),
            ("double-commit", 3, "COMMIT_ID_MISMATCH"),
            ("mixed-environment", 3, "ENVIRONMENT_MISMATCH"), ("mixed-build", 3, "BUILD_MISMATCH")]:
        CASES.append((label, code, diagnosis, EXAMPLES[label], None, None))
    for name, file_id, idx, key, value, code, issue in [
            ("contract", 1, 1, "contract", "v2", 3, "CONTRACT_MISMATCH"),
            ("replica", 2, 0, "replica", "copy-B", 3, "REPLICA_MISMATCH"),
            ("event", 0, 1, "operation_id", "other-event", 3, "OPERATION_ID_MISMATCH"),
            ("wrong-key", 1, 1, "business_key", "other-key", 3, "BUSINESS_KEY_MISMATCH"),
            ("payload", 0, 1, "payload_sha256", "a"*64, 3, "PAYLOAD_SHA256_MISMATCH"),
            ("bad-digest", 2, 0, "payload_sha256", "xyz", 2, "INVALID_FIELD"),
            ("receipt-reference", 2, 0, "receipt_id", "other", 3, "RECEIPT_ID_MISMATCH"),
            ("wrong-readback", 1, 1, "object_id", "other", 3, "OBJECT_ID_MISMATCH"),
            ("wrong-original-ticket", 1, 0, "object_id", "other", 3, "OBJECT_ID_MISMATCH"),
            ("wrong-readback-ref", 1, 1, "receipt_id", "other", 3, "RECEIPT_ID_MISMATCH"),
            ("commit-reference", 2, 0, "commit_id", "other", 3, "COMMIT_ID_MISMATCH"),
            ("confirm-timeout", 2, 0, "attempt_id", "A1", 3, "CONFIRM_TIMEOUT"),
            ("unconfirmed", 2, 0, "state", "pending", 3, "INVALID_STATE"),
            ("action-mismatch", 1, 1, "kind", "commit", 3, "ACTION_MISMATCH"),
            ("missing-write-match", 1, 0, "attempt_id", "A9", 1, "REQUEST_NOT_FOUND"),
            ("missing-confirm-match", 2, 0, "attempt_id", "A9", 1, "REQUEST_NOT_FOUND"),
            ("malformed-type", 1, 0, "receipt_id", True, 2, "INVALID_FIELD"),
            ("blank-identifier", 0, 1, "operation_id", "", 2, "INVALID_FIELD"),
            ("mixed-type", 0, 0, "business_key", ["x"], 2, "INVALID_FIELD"),
            ("wrong-schema-token", 0, 0, "extra", "leak", 2, "EXTRA_FIELD")]:
        doc = copy.deepcopy(EXAMPLES["lost-reply"])
        doc[F[file_id]]["records"][idx][key] = value
        CASES.append((name, code, issue, doc, None, None))

    def add(name, code, issue, mutate=None, alter=None, pin=None):
        doc = copy.deepcopy(EXAMPLES["lost-reply"])
        if mutate:
            mutate(*(doc[k]["records"] for k in F))
        CASES.append((name, code, issue, doc, alter, pin))

    def as_retry(q, r, a):
        q[1]["action"] = "write"
        r[1]["kind"] = "commit"

    def same_object(q, r, a):
        as_retry(q, r, a)
        r[1]["commit_id"] = "C-18"

    def normal(q, r, a):
        q.pop(1)
        q[0]["outcome"] = "replied"
        r.pop(1)
        a[0]["attempt_id"] = "A1"

    def unknown_order(q, r, a):
        q.append(dict(q[0], attempt_id="A3"))
        r[0]["attempt_id"] = "A3"

    add("orphan-write", 1, "WRITE_WITHOUT_COMMIT",
        lambda q,r,a: q.append(dict(q[0], attempt_id="A3")))
    add("duplicate-pin", 2, "REPEATED_PIN", alter="duplicate-pin", pin="good")
    add("normal", 0, None, normal)
    add("same-commit-retry", 0, None, as_retry)
    add("same-target-other-commit", 3, "COMMIT_ID_MISMATCH", same_object)
    add("out-of-order", 1, "READBACK_BEFORE_COMMIT_EVIDENCE", unknown_order)
    add("duplicate-request", 0, None, lambda q,r,a: q.append(q[0].copy()))
    add("duplicate-ack", 0, None, lambda q,r,a: a.append(a[0].copy()))
    add("reused-attempt", 3, "OUTCOME_MISMATCH", lambda q,r,a: q.append(dict(q[0], outcome="replied")))
    add("client-success-only", 1, "NO_COMMIT", lambda q,r,a: r.clear())
    add("no-original", 1, "NO_COMMIT", lambda q,r,a: r.pop(0))
    add("no-reply-evidence", 1, "REPLY_NOT_FOUND", lambda q,r,a: r.pop(1))
    add("missing-receipt-id", 1, "MISSING_FIELD", lambda q,r,a: r[0].pop("receipt_id"))
    add("no-confirm", 1, "EMPTY", lambda q,r,a: a.clear())
    add("no-receipt-file", 1, "NO_FILE", alter="absent")
    add("no-request", 1, "NO_FILE", alter="no-request")
    add("hardlink", 2, "UNSAFE_FILE", alter="hardlink")
    add("link", 2, "UNSAFE_FILE", alter="link")
    add("dir-link", 2, "UNSAFE_DIRECTORY", alter="dir-link")
    add("extra-file", 2, "EXTRA_FILE", alter="extra")
    add("pinned", 0, None, pin="good")
    add("pin-mismatch", 3, "DIGEST_MISMATCH", pin="0"*64)
    add("pin-syntax", 2, "INVALID_PIN", pin="bad")
    for name in ["truncated", "duplicate", "nonfinite", "too-deep", "bad-utf8"]:
        add(name, 2, "INVALID_JSON", alter=name)
    add("oversized", 2, "UNSAFE_FILE", alter="oversized")
    add("human", 3, "OBJECT_ID_MISMATCH", lambda q,r,a: a[0].update(object_id="T-18"), alter="human")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snap(base):
    return {p.name: "link" if p.is_symlink() else sha(p) for p in sorted(base.iterdir())}


def one(tmp, case):
    name, expect, diagnosis, doc, alter, pin = case
    d = tmp / name
    GEN["write"](d, doc)
    if name in EXAMPLES and snap(d) != snap(ROOT / "examples" / name):
        raise RuntimeError("Frozen examples drift: " + name)
    r = d / F[1]
    selected = d
    overrides = {"truncated": b"{", "duplicate": b'{"records":[],"records":[]}',
                 "nonfinite": b'{"records":NaN}', "too-deep": b"["*8000 + b"]"*8000,
                 "bad-utf8": b"\xff", "oversized": b"x" * (1024*1024+1)}
    if alter in overrides:
        r.write_bytes(overrides[alter])
    elif alter == "extra":
        (d / "unexpected.json").write_text("{}")
    elif alter == "absent":
        r.unlink()
    elif alter == "no-request":
        (d / F[0]).unlink()
    elif alter in ("link", "hardlink"):
        target = tmp / (name + ".synthetic")
        r.rename(target)
        (r.symlink_to(target) if alter == "link" else os.link(target, r))
    elif alter == "dir-link":
        selected = tmp / "linked"
        selected.symlink_to(d, target_is_directory=True)
    before = snap(d)
    args = ["receipt_check.py", selected.name]
    if alter != "human":
        args.append("--json")
    if pin:
        pin = hashlib.sha256("".join(before[n]+"  "+n+"\n" for n in F).encode()).hexdigest() if pin == "good" else pin
        if alter == "duplicate-pin":
            args.extend(["--expect-sha256", "0"*64])
        args.extend(["--expect-sha256", pin])
    proc = subprocess.run([sys.executable, "-IBS", str(ROOT / args[0]), *args[1:]],
                          capture_output=True, text=True, cwd=tmp, timeout=12)
    after = snap(d)
    ok = proc.returncode == expect and before == after and not proc.stderr
    if alter == "human":
        ok = ok and diagnosis in proc.stdout and "receipts.json/records/0/object_id" in proc.stdout
    else:
        try:
            report = json.loads(proc.stdout)
            ok = (ok and report["exit_code"] == expect and report["status"] == SCHEMA[expect]
                  and report["execution_authorized"] is False
                  and report["source_authenticity"] == "not_verified"
                  and (not diagnosis or diagnosis in {e["code"] for e in report["issues"]}))
            if expect == 0:
                ok = ok and report["distinct_commit_ids_seen"] == 1 and not report["issues"]
        except (KeyError, ValueError):
            ok = False
    print(json.dumps(dict(case=name, args=args, expected_exit=expect, expected_issue=diagnosis,
                          exit=proc.returncode, stdout=proc.stdout, stderr=proc.stderr,
                          before=before, after=after, passed=ok), sort_keys=True))
    return ok


if __name__ == "__main__":
    setup()
    if STATE != {"initial_writes": 1, "recovery_writes": 0, "objects_after": 1,
                 "same_row": True, "synthetic_only": True}:
        raise SystemExit("Unexpected synthetic SQLite trace")
    with tempfile.TemporaryDirectory(prefix="receipt-check-") as temp:
        successes = sum(one(Path(temp), c) for c in CASES)
    print(json.dumps({"passed": successes, "total": len(CASES), "sqlite": STATE}, sort_keys=True))
    sys.exit(int(successes != len(CASES)))
