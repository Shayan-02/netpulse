#!/usr/bin/env bash
# The report scans the installed dependency set rather than resolving packages again.
set -euo pipefail
requires="$1"
report="$2"
test -s "$requires"
audit_env="$(mktemp -d)"
trap 'rm -rf "$audit_env"' EXIT
python -m venv "$audit_env"
"$audit_env/bin/python" -m pip install --upgrade 'pip>=26.2' 'setuptools>=84.1.0'
"$audit_env/bin/python" -m pip install 'pip-audit==2.10.1'
status=0
"$audit_env/bin/python" -m pip_audit --strict --no-deps --disable-pip \
    -r "$requires" --format json --output "$report" || status=$?
# Print only package/version/advisory IDs (not untrusted advisory descriptions).
if test -s "$report"; then
    python - "$report" <<'PY'
import json, sys
with open(sys.argv[1]) as stream:
    report = json.load(stream)
for package in report["dependencies"]:
    for vuln in package.get("vulns", []):
        print(package["name"], package["version"], vuln["id"], vuln["fix_versions"])
PY
fi
exit "$status"
