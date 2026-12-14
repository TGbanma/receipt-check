# Trust and handling

Use a trusted Python interpreter and a private, immutable, pre-exported directory on a local POSIX filesystem. Keep the program separate from inputs. Do not point the checker at a production path. Inputs are fixed filenames; symlinks, hard links, extra files, non-regular files, unexpected keys and oversized inputs are refused. The tool checks stable file metadata while reading; this does not create an atomic snapshot or defend against a hostile host or concurrent privileged writer.

Output omits business values but digests and issue locations may still be sensitive. Never post raw logs, credentials, private paths, or customer data. For a suspected vulnerability, use the repository's private vulnerability reporting feature if available. Otherwise, request a private contact channel without including technical details or sensitive information in a public issue. Share only synthetic reproductions.

The checker does not establish identity, trust the exporter, sign records, authorize retries, contact services, or execute workflow actions. Missing evidence is unknown, not a negative business outcome.
