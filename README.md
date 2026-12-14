# Receipt Check · AI 写回对账器

**Did a retry produce another ticket, or another copy of the same receipt?**
一次超时、两次调用，是多建了一张工单，还是多收到了一份回执？

Version 0.1.0 is licensed under the [MIT License](LICENSE). All examples are synthetic.
0.1.0 采用 [MIT 许可证](LICENSE)。只用标准库，检查已导出的材料，不连业务系统、不读业务库、不重试。

## Try it in 30 seconds / 先看一眼

Extract the release archive into a new directory or use a clean checkout. From that directory, use a trusted CPython 3.11+ on macOS or Linux, with SQLite for the demo/tests. No account, model, server, installer or network. Use a frozen export rather than a live directory.
在本目录运行以下命令。前三条是单案；第二、三条故意非零。不要在开了 set -e 的脚本里串联这三条。

    python3 -IBS receipt_check.py examples/lost-reply
    python3 -IBS receipt_check.py examples/wrong-ticket
    python3 -IBS receipt_check.py examples/unknown --json

- **0 · consistent / 已交材料内部一致，仍待人工核验。** C-17 committed once in the demo database, the caller timed out, then A2 looked up R-17. The tool sees matching identifiers.
- **3 · conflict / 已知矛盾。** The ticket on the downstream confirmation differs from the one on the server receipt. Look for OBJECT_ID_MISMATCH and two exact field locations.
- **1 · missing / 缺件，结果未知。** A timeout alone proves neither success nor failure. Obtain the original server evidence. Do not automatically retry.
- **2 · malformed / 格式或输入范围不符合要求。** Inspect the schema, types or directory safety. Invalid CLI syntax also exits 2 and uses standard argparse stderr.

| Included export | Exit | Interpretation |
|---|---:|---|
| lost-reply | 0 | 权威提交后客户端超时，原键只读查回同一张工单 |
| same-ticket-repeat | 0 | 同一提交回执被重复记录，不多计 |
| unknown | 1 | 只有超时，缺原票与确认 |
| wrong-ticket | 3 | 原票 T-17，下游确认 T-18 |
| double-commit | 3 | 同一业务键对应两笔不同提交 |
| mixed-environment | 3 | 不同环境拼接 |
| mixed-build | 3 | 构建组合混用 |

## Use your own exports / 换成自己的脱敏样本

1. Export **one logical write** to a dedicated directory with exactly three files. Map the client log to **request.json**, durable server records to **receipts.json**, and downstream confirmation to **confirmations.json**. Copy the shape in [lost-reply](examples/lost-reply/). See [FORMAT.md](FORMAT.md) for the complete contract.
2. 以原业务键关联重试；每次调用有独立 attempt_id。保留服务端稳定 commit_id、原回执 receipt_id 和目标 object_id。不要把一次调用 ID 当提交 ID，不要按时间猜测，不从上游补造下游缺失字段。无法取得原件时保留缺件。
3. Run the CLI with --json to obtain field locations and SHA-256s. Optionally pin a digest obtained through a separate trusted channel:

       python3 -IBS receipt_check.py examples/lost-reply --json --expect-sha256 204c22eb43e2ec15206f3b351d3e8e6ec946331699e2438e8a2f6f4e0546434d

**Boundaries:** No verification of source identity, signatures, log completeness, global exactly-once execution, client adoption, or authorization. A consistent report never grants permission to execute, publish, approve or retry. Presented hashes are not signatures. Only the normalized records are compared; this is not a generic log parser.
**边界：** 校验结果只覆盖送检材料。两份伪造但彼此一致的导出也可能通过。未提交的重复写入无法排除。发现冲突查服务端原记录，缺件先补证，均不自动发起动作。

## Replay / 复跑

    sh ci.sh
    python3 -IBS test_receipts.py
    python3 -IBS make_examples.py new-synthetic-examples

Use any **nonexistent** output directory for the last command. The generator writes only synthetic JSON there. The first test uses an SQLite :memory: ticket store. The recovery lookup is query-only. Negative examples are controlled modifications of exports, not actual production writes. The checks themselves never open SQLite. The test suite creates and removes only its own temporary cases and emits JSON Lines with expected/actual results, exit codes, original streams and before/after file hashes. A passing suite includes expected failures. For local continuous integration, run **sh ci.sh** from a clean checkout; no secret, install or upload step is needed.

## Frozen release archive

[Download v0.1.0](./receipt-check-v0.1.0.zip?raw=1). SHA-256:

    0e99912e68d6eb6b1ce8a0eea526e071fcab58d821f83e0f9fcf4c8e3dbfbecc
