#!/bin/sh
# Local CI entry. No network, installer, checkout or publishing.
set -eu
cd "$(dirname "$0")"
: "${PYTHON:=python3}"
"$PYTHON" -IBS receipt_check.py examples/lost-reply --json --expect-sha256 204c22eb43e2ec15206f3b351d3e8e6ec946331699e2438e8a2f6f4e0546434d
"$PYTHON" -IBS test_receipts.py
