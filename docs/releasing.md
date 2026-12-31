# Maintainer release checklist

This preview does not publish packages or images on ordinary branch pushes.
Packages, tags, live integrations and production release decisions require
maintainer review. The public [netpulse PyPI name](https://pypi.org/project/netpulse/)
is used by a different project. Do not instruct users to install it from PyPI;
use reviewed source or the owner-scoped GHCR image. A separate verified distribution
name would be needed for future PyPI publishing.

1. Review the PR, confirm all CI jobs are green (including Chromium and package
   build), and review [security](../SECURITY.md) and [roadmap](roadmap.md).
2. In an isolated, authorized staging environment, test upgrades from a backed-up
   database, scoped HTTP/TLS/SNMP fixtures, real notification destinations, recovery
   from restart and MFA recovery. Run an independent security review and
   representative benchmarks; this synthetic benchmark alone is not a production gate.
3. Build the container on Linux amd64 and arm64 using the manually dispatched
   release-image workflow (no registry push unless a version tag is selected).
4. Confirm GHCR package permissions and visibility, review the documented
   deployment configuration, and ensure the tagged source version matches
   `pyproject.toml` and `netpulse.__version__`.
5. Only after approval, create the matching `v<version>` tag on the reviewed
   source. Tag-triggered publication is gated by lint, tests and a correctness
   benchmark. The GHCR build publishes both architecture manifests.
6. Verify published image digest, version and a fresh loopback-only run.
   Share the actual installation command and release notes only after publishing.

For local build verification:

```bash
python -m pip install build twine
python -m build && python -m twine check dist/*
python -m pip install dist/*.whl
netpulse-demo --help
```

If release validation fails, do not move a released tag or overwrite published
artifacts; correct the issue and prepare a new version.
