#!/usr/bin/env python3
"""Receipt Check 0.1: offline reconciliation of one logical write, never an executor."""
import argparse
import hashlib
import json
import os
import re
import stat
import sys

VERSION = "0.1.0"
SCHEMA = "receipt-check/v1"
FILES = ("request.json", "receipts.json", "confirmations.json")
COMMON = ("environment", "build", "contract", "replica", "operation_id",
          "business_key", "payload_sha256")
BIND = ("object_id", "receipt_id", "commit_id")
ROLES = (("action", "outcome"), ("kind",) + BIND, ("state",) + BIND)
OPTIONS = {"action": ("write", "readback"), "outcome": ("timeout", "replied"),
           "kind": ("commit", "readback"), "state": ("confirmed",)}
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}")
DIGEST = re.compile(r"[a-f0-9]{64}")
LIMIT = 1024 * 1024
MAX_ROWS = 256
EXIT = {"consistent": 0, "missing": 1, "malformed": 2, "conflict": 3}
PRIORITY = ("malformed", "conflict", "missing", "consistent")


def bad(*args):
    raise ValueError("non-strict JSON")


def depth_guard(data):
    """Reject excess depth before JSON parsing, independent of interpreter limits."""
    depth, quoted, escaped = 0, False, False
    for ch in data:
        if escaped:
            escaped = False
        elif quoted and ch == 92:
            escaped = True
        elif ch == 34:
            quoted = not quoted
        elif not quoted:
            if ch in (91, 123):
                depth += 1
                if depth > 8:
                    bad()
            elif ch in (93, 125):
                depth -= 1


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            bad()
        obj[key] = value
    return obj


def directory(path):
    """Walk the selected directory, without resolving any symlink."""
    if not path or "\x00" in path:
        bad()
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/" if os.path.isabs(path) else ".", flags)
    try:
        for part in path.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                bad()
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def fingerprint(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def read_file(parent, name):
    """Reject links and special files before open. No supplied filename lookups."""
    st = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > LIMIT:
        bad()
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as handle:
        if fingerprint(os.fstat(fd)) != fingerprint(st):
            bad()
        data = handle.read(LIMIT + 1)
        if len(data) != st.st_size or fingerprint(os.fstat(fd)) != fingerprint(st):
            bad()
        return data, fingerprint(st)


class Check:
    def __init__(self):
        self.issues = []
        self.hashes = {}
        self.snapshot = None
        self.rows = [[], [], []]

    def issue(self, category, code, where, remedy, other=None):
        entry = {"category": category, "code": code, "at": where, "next": remedy}
        if other:
            entry["compare_with"] = other
        self.issues.append(entry)

    def shape(self, obj, required, at):
        if not isinstance(obj, dict):
            self.issue("malformed", "OBJECT_REQUIRED", at, "Supply a JSON object.")
            return False
        extras = set(obj) - set(required)
        if extras:
            self.issue("malformed", "EXTRA_FIELD", at, "Use only documented fields.")
        for key in required:
            if key not in obj:
                self.issue("missing", "MISSING_FIELD", at + "/" + key,
                           "Provide this field from its source.")
        return not extras and set(obj) == set(required)

    def decode(self, index, data):
        filename = FILES[index]
        try:
            depth_guard(data)
            doc = json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                             parse_float=bad, parse_constant=bad, parse_int=bad)
        except (ValueError, RecursionError):
            self.issue("malformed", "INVALID_JSON", filename,
                       "Supply strict UTF-8 JSON, unique keys and string fields.")
            return
        if not self.shape(doc, ("schema", "records"), filename):
            return
        if doc["schema"] != SCHEMA:
            self.issue("malformed", "SCHEMA", filename + "/schema", "Use " + SCHEMA + ".")
            return
        rows = doc["records"]
        if not isinstance(rows, list) or len(rows) > MAX_ROWS:
            self.issue("malformed", "RECORDS", filename + "/records",
                       "Supply an array of at most 256 rows.")
            return
        if not rows:
            self.issue("missing", "EMPTY", filename + "/records", "Supply original records.")
        fields = COMMON + ("attempt_id",) + ROLES[index]
        for pos, row in enumerate(rows):
            at = filename + "/records/" + str(pos)
            if not self.shape(row, fields, at):
                continue
            valid = True
            for key in fields:
                value = row[key]
                pattern = DIGEST if key == "payload_sha256" else TOKEN
                if not isinstance(value, str) or not pattern.fullmatch(value):
                    self.issue("malformed", "INVALID_FIELD", at + "/" + key,
                               "Check identifier or SHA-256 syntax.")
                    valid = False
                elif key in OPTIONS and value not in OPTIONS[key]:
                    self.issue("conflict", "INVALID_STATE", at + "/" + key,
                               "Expected " + " or ".join(OPTIONS[key]) + ".")
                    valid = False
            if valid:
                self.rows[index].append((at, row))

    def read(self, path, expected):
        try:
            parent = directory(path)
        except FileNotFoundError:
            self.issue("missing", "NO_DIRECTORY", ".", "Provide the input directory.")
            return
        except (OSError, ValueError):
            self.issue("malformed", "UNSAFE_DIRECTORY", ".",
                       "Use an accessible directory with no symlinks or parent traversal.")
            return
        try:
            stamps = {}
            before = fingerprint(os.fstat(parent))
            with os.scandir(parent) as entries:
                if any(e.name not in FILES for e in entries):
                    self.issue("malformed", "EXTRA_FILE", ".",
                               "Keep only the three canonical input files.")
            for index, name in enumerate(FILES):
                try:
                    data, stamps[name] = read_file(parent, name)
                except FileNotFoundError:
                    self.issue("missing", "NO_FILE", name, "Supply the source file.")
                    continue
                except (ValueError, OSError):
                    self.issue("malformed", "UNSAFE_FILE", name,
                               "Use a stable regular file, no links, at most 1 MiB.")
                    continue
                self.hashes[name] = hashlib.sha256(data).hexdigest()
                self.decode(index, data)
            if (fingerprint(os.fstat(parent)) != before or
                    any(fingerprint(os.stat(n, dir_fd=parent, follow_symlinks=False)) != s
                        for n, s in stamps.items())):
                self.issue("malformed", "MUTATED", ".", "Freeze the input before checking.")
            if len(self.hashes) == len(FILES):
                manifest = "".join(self.hashes[n] + "  " + n + "\n" for n in FILES)
                self.snapshot = hashlib.sha256(manifest.encode("ascii")).hexdigest()
                if expected and self.snapshot != expected:
                    self.issue("conflict", "DIGEST_MISMATCH", ".",
                               "Check the three file digests against the trusted manifest.",
                               "--expect-sha256")
        except OSError:
            self.issue("malformed", "UNSTABLE_DIRECTORY", ".", "Check access and stability.")
        finally:
            os.close(parent)

    def compare(self, a, b, keys):
        for key in keys:
            if a[1][key] != b[1][key]:
                self.issue("conflict", key.upper() + "_MISMATCH", b[0] + "/" + key,
                           "Reconcile both source records; do not retry automatically.",
                           a[0] + "/" + key)

    def reconcile(self):
        requests, receipts, confirmations = self.rows
        all_rows = requests + receipts + confirmations
        if not all_rows:
            return
        for item in all_rows[1:]:
            self.compare(all_rows[0], item, COMMON)
        attempts = {}
        for item in requests:
            at, row = item
            key = row["attempt_id"]
            if key in attempts:
                self.compare(attempts[key], item, ("action", "outcome"))
            else:
                attempts[key] = item
        if requests and requests[0][1]["action"] != "write":
            self.issue("missing", "ORIGINAL_WRITE", requests[0][0] + "/action",
                       "Supply the original write before readbacks.")
        # One logical write may have many observations but only one commit identity.
        commits = [pair for pair in receipts if pair[1]["kind"] == "commit"]
        if not commits:
            self.issue("missing", "NO_COMMIT", FILES[1] + "/records",
                       "Obtain the original server commit; a client timeout proves nothing.")
        evidence = commits or receipts or confirmations
        if evidence:
            for item in receipts + confirmations:
                self.compare(evidence[0], item, BIND)
        seen_receipts = {}
        for item in receipts:
            at, row = item
            key = row["attempt_id"]
            if key not in attempts:
                self.issue("missing", "REQUEST_NOT_FOUND", at + "/attempt_id",
                           "Supply the matching request attempt.", FILES[0] + "/records")
                continue
            req_at, req = attempts[key]
            if (req["action"] == "write") != (row["kind"] == "commit"):
                self.issue("conflict", "ACTION_MISMATCH", at + "/kind",
                           "Separate write receipts from readbacks.", req_at + "/action")
            seen_receipts[key] = item
        observed_commit = False
        for key, (at, row) in attempts.items():
            if row["action"] == "write" and key in seen_receipts:
                observed_commit = True
            if not observed_commit and row["action"] == "readback" and key in seen_receipts:
                self.issue("missing", "READBACK_BEFORE_COMMIT_EVIDENCE", at + "/attempt_id",
                           "Supply the original commit before recovery.", FILES[1] + "/records")
            if row["action"] == "write" and key not in seen_receipts:
                self.issue("missing", "WRITE_WITHOUT_COMMIT", at + "/attempt_id",
                           "Obtain the server commit for this attempt or keep it unresolved.",
                           FILES[1] + "/records")
            if row["outcome"] == "replied" and key not in seen_receipts:
                self.issue("missing", "REPLY_NOT_FOUND", at + "/attempt_id",
                           "Supply the receipt for the reported reply.", FILES[1] + "/records")
        for at, row in confirmations:
            key = row["attempt_id"]
            if key not in attempts:
                self.issue("missing", "REQUEST_NOT_FOUND", at + "/attempt_id",
                           "Supply the matching request attempt.", FILES[0] + "/records")
            elif attempts[key][1]["outcome"] != "replied":
                self.issue("conflict", "CONFIRM_TIMEOUT", at + "/attempt_id",
                           "Confirm a returned receipt, not the timed-out attempt.",
                           attempts[key][0] + "/outcome")
            if key not in seen_receipts:
                self.issue("missing", "CONFIRMATION_WITHOUT_RECEIPT", at + "/attempt_id",
                           "Supply the receipt for this attempt.", FILES[1] + "/records")

    def report(self):
        kinds = {item["category"] for item in self.issues}
        status = next(s for s in PRIORITY if s in kinds or s == "consistent")
        commits = [row for _, row in self.rows[1] if row["kind"] == "commit"]
        return {"format": "receipt-check/report-v1", "version": VERSION,
                "status": status, "exit_code": EXIT[status], "execution_authorized": False,
                "scope": "presented_records_only", "source_authenticity": "not_verified",
                "rows_valid": dict(zip(FILES, map(len, self.rows))),
                "distinct_commit_ids_seen": len({r["commit_id"] for r in commits}),
                "distinct_commit_objects_seen": len({r["object_id"] for r in commits}),
                "bundle_sha256": self.snapshot, "files_sha256": self.hashes,
                "issues": self.issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("directory", help="dedicated frozen input directory")
    parser.add_argument("--json", action="store_true", help="print deterministic JSON")
    parser.add_argument("--expect-sha256", action="append", default=[], help="expected bundle digest, obtained separately")
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args()
    check = Check()
    if len(args.expect_sha256) > 1:
        check.issue("malformed", "REPEATED_PIN", "--expect-sha256", "Supply a single pin.")
    elif args.expect_sha256 and not DIGEST.fullmatch(args.expect_sha256[0]):
        check.issue("malformed", "INVALID_PIN", "--expect-sha256", "Use 64 lowercase hex digits.")
    else:
        check.read(args.directory, args.expect_sha256[0] if args.expect_sha256 else None)
        check.reconcile()
    report = check.report()
    if args.json:
        print(json.dumps(report, sort_keys=True, ensure_ascii=True))
    else:
        title = {"consistent": "CONSISTENT / manual review", "missing": "MISSING / unknown",
                 "conflict": "CONFLICT / inspect evidence", "malformed": "MALFORMED / invalid input"}
        print(title[report["status"]], "| observed commit IDs:", report["distinct_commit_ids_seen"],
              "| objects:", report["distinct_commit_objects_seen"])
        for issue in report["issues"]:
            print(" ", issue["code"], issue["at"],
                  ("<-> " + issue["compare_with"]) if "compare_with" in issue else "",
                  "|", issue["next"])
        print("Bundle SHA-256:", report["bundle_sha256"] or "incomplete")
        print("Presented records only. No verification of authenticity; no execution or retry authority.")
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
