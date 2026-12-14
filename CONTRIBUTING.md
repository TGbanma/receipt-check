# Contributing & maintenance

Contribute only material you may license under this repository's MIT License. Use synthetic records for issues, pull requests, and fixtures. Do not include real receipts, account details, unreleased source, or customer data.

Propose changes with a reproducible **synthetic** case, expected status and diagnostic, and a negative control. Run sh ci.sh on a clean checkout. Preserve before/after fixture hashes and distinguish a missing field from a conflicting value. Keep the checker read-only and free of network and third-party dependencies. No real source logs. Changes in business semantics require a new schema revision, migration notes and tests retaining the old behavior.

For integrations, include a minimal synthetic input directory, the exact command, the expected and actual status, and fields that your source could not supply. Can't export an authoritative receipt? Explain what's missing rather than inventing a commit identifier.
