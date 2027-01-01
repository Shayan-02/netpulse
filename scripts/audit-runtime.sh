#!/usr/bin/env bash
# The report scans the installed dependency set rather than resolving packages again.
set -euo pipefail
requires="$1"
report="$2"
test -s "$requires"
audit_env="$(mktemp -d)"
trap 'rm -rf "$audit_env"' EXIT
python -m venv "$audit_env"
"$audit_env/bin/python" -m pip install 'pip-audit==2.10.1'
"$audit_env/bin/python" -m pip_audit --strict --no-deps --disable-pip \
    -r "$requires" --format json --output "$report"
