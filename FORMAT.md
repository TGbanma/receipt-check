# receipt-check/v1 · 一个目录只核一笔逻辑写入

## Input / 输入

Use a frozen, dedicated real directory, no parent traversal or symlinks in the path (on macOS use a relative folder or canonical /private/tmp, not /tmp). Exactly three single-link regular files, each at most 1 MiB. No extra files, including hidden files. Use UTF-8 JSON without a BOM; no repeated keys, numeric literals, NaN or Infinity. Maximum JSON nesting is eight. The envelope has exactly two keys: **schema** (string "receipt-check/v1") and **records** (array, at most 256 objects). Empty arrays are missing evidence. No path fields or external references. All values in each record are strings with no normalization or trimming.

| Required on every record | Meaning |
|---|---|
| environment, replica | Same environment and isolated copy/tenant; use stable pseudonyms. |
| build, contract | Frozen deployment-set identifier (not an individual component version), and data contract revision. |
| operation_id, business_key | Immutable event reference and scoped deduplication key; neither changes during retries. Include project/tenant separation in the exported scope. |
| payload_sha256 | 64 lowercase hex SHA-256 of the same canonical payload bytes. The checker compares declarations; it never sees or rehashes the payload. |
| attempt_id | ID of this call. A retry or lookup gets a different ID. One attempt may be observed multiple times. |

All strings except the digest must match the full ASCII expression **[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}**. Use stable tokens, not sensitive text. A slash in an identifier is data, never a path. Each file also has these required fields per record:

| File | Fields and constraints |
|---|---|
| request.json | action: write or readback; outcome: replied or timeout. Records in the original attempt order, first distinct attempt a write. A repeated attempt ID must have the same fields. |
| receipts.json | kind: commit for a write or replay, readback for an explicit lookup; object_id, receipt_id, commit_id. For an idempotent replay export the original commit and receipt IDs, not transport-envelope IDs. |
| confirmations.json | state: confirmed; object_id, receipt_id, commit_id. Reference a replied attempt with a matching server receipt. A timeout is not an acknowledgment. |

The profile assumes one downstream confirmation obligation per **operation**, not per attempt. At least one confirmation is required. Every write attempt (even a timeout) needs evidence linking it to an original commit; a later, unrelated success cannot settle it. A replied lookup needs a readback receipt and an earlier write with a commit. A timed-out lookup is not a write: it cannot be used for a confirmation and need not have a reply. Multiple observations and repeated identical confirmations are permissible. More than one commit ID for the same operation is conflicting even if the target matches. A mismatched receipt or object may be cross-binding; do not infer a physical duplicate from that alone. If an attempt cannot be matched, request the missing evidence. Attempts have a declared order, not a trusted wall clock.

映射要点：业务键是重投前后不变的业务标识，调用 ID 只关联单次请求；提交 ID 由持久化方给出。只有“工具调用成功”的文本没有权威回执，不能填入 commit。无服务端提交标识、确认引用或稳定业务键时，此版本不能自动补齐。下游若只能提供按事件绑定、没有对应调用号，保留为缺件。显式跳过、撤权、审批权限及跨批关联不属于此三表协议。

## Output / 输出

- Single JSON object on stdout with --json, otherwise a human summary. Exits 2 malformed, 3 conflict, 1 missing, 0 consistent (priority in that order). Incorrect invocation uses stderr and exit 2.
- issues[].at uses a fixed file name plus JSON Pointer, zero-based. compare_with points to the other record if known. next is a suggested evidence check, never an action performed by this tool.
- rows_valid and distinct_commit_ids_seen / distinct_commit_objects_seen summarize independently well-formed declarations, not verified business counts. Inspect issues before interpreting these numbers.
- files_sha256 hashes original bytes. bundle_sha256 hashes the ASCII concatenation of **digest + two spaces + filename + LF**, in fixed order request.json, receipts.json, confirmations.json. Incomplete inputs may not have a bundle digest. --expect-sha256 accepts one lowercase bundle digest independently obtained from a trusted manifest. Matching it verifies only that the three input byte strings match that pin.
- source_authenticity = not_verified; execution_authorized = false, always. Output does not reproduce input text or IDs. Even digests and issue locations may be sensitive.
