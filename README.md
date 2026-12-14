# Receipt Check

When an agent retried after a timeout, did it create a second ticket or see the same receipt twice? Receipt Check reconciles an exported request, a server's durable receipt, and the downstream acknowledgment. It runs locally with the Python standard library. It does not connect to a service, verify evidence authenticity, or authorize retries.

**[Download the complete v0.1.0 source archive](./receipt-check-v0.1.0.zip?raw=1).** This repository distributes the release as one ZIP so the complete source, tests, and all seven synthetic examples stay together. The ZIP contains 30 files. SHA-256:

    0e99912e68d6eb6b1ce8a0eea526e071fcab58d821f83e0f9fcf4c8e3dbfbecc

## Run locally

On macOS or Linux, use CPython 3.11+ with SQLite support for the demos and tests. From the folder containing the downloaded ZIP:

    shasum -a 256 receipt-check-v0.1.0.zip
    mkdir receipt-check-v0.1.0
    unzip receipt-check-v0.1.0.zip -d receipt-check-v0.1.0
    cd receipt-check-v0.1.0
    sh ci.sh
    python3 -IBS receipt_check.py examples/lost-reply --json

If shasum is unavailable, use sha256sum and compare against the digest above. The smoke example should exit 0 (presented evidence is consistent, still subject to human review). Other statuses are missing evidence (1), malformed input (2), and conflict (3). See the README and FORMAT inside the archive for details.

它用于离线核对 AI 写回的原请求、服务端回执和下游确认。完整源码、测试和合成例子都在同一个 ZIP 里，无需模型或联网。结果一致只是交来的证据能对上，不代表可自动重试。

[MIT License](./LICENSE).
