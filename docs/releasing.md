# Maintainer release checklist

This preview does not publish packages or images on ordinary branch pushes.
Packages, tags, live integrations and production release decisions require
maintainer review. The public [netpulse PyPI name](https://pypi.org/project/netpulse/)
is used by a different project. Do not instruct users to install it from PyPI;
use reviewed source or the owner-scoped GHCR image. A separate verified distribution
name would be needed for future PyPI publishing.

1. Review the PR, confirm all CI and Build container release jobs are green
   (including Chromium, package build, both container architectures and runtime CVE audits), and
   review [security](../SECURITY.md) and [roadmap](roadmap.md).
2. In an isolated, authorized staging environment, test upgrades from a backed-up
   database, scoped HTTP/TLS/SNMP fixtures, real notification destinations, recovery
   from restart and MFA recovery. Run an independent security review and
   representative benchmarks; this synthetic benchmark alone is not a production gate.
3. The Build container release workflow runs automatically on PR updates, even
   before it exists on `main`. It builds the release Dockerfile separately for
   Linux amd64 and arm64 (using QEMU for emulation), checks the installed version,
   SNMP import, non-root runtime, package dependencies and local HTTP endpoints.
   Each container runs with no external network, no published port, generated
   synthetic credentials and polling disabled. The staged application also checks
   login, RBAC, scoped monitoring, token and MFA lifecycle, and persisted records
   after restarting the container. Standalone images require authentication by
   default; the loopback scope is the safe image default. These read-only jobs never log in to GHCR
   or push an image. Manual branch dispatch is also available once the workflow
   exists on the default branch; dispatch never publishes, even on a tag. Only a
   version-tag push can run the publication job, which builds and pushes the
   combined architecture manifest. The PR jobs do not test registry access.
4. Confirm GHCR package permissions and visibility, review the documented
   deployment configuration, and ensure the tagged source version matches
   `pyproject.toml` and `netpulse.__version__`.
5. Only after approval, create the matching `v<version>` tag on the reviewed
   source. Tag-triggered publication is gated by lint, tests and a correctness
   benchmark, both architecture staging tests and their exact Python dependency audits.
   The GHCR build publishes both architecture manifests. The release job rebuilds
   from the same source; dependency resolution can change between builds, so inspect
   its digest and repeat the audit of published images before wider deployment.
6. Verify published image digest, version and a fresh loopback-only run.
   After publication, set the exact verified tag as `VERSION`, inspect it with
   `docker buildx imagetools inspect ghcr.io/shayan-02/netpulse:$VERSION`, and
   record the resulting index digest (plus both platform manifests) in the
   release notes. Users can pull the immutable `ghcr.io/shayan-02/netpulse@sha256:…`
   reference. Never invent a digest or describe an unverified image as released.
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

## Supply-chain verification

All GitHub and Docker actions reference full commit SHAs resolved from their official
version tags. Dependabot proposes updates. CI checks resolved Python 3.11–3.13
runtime dependencies (including SNMP), and each release-image test records its exact
installed Python package inventory. The `pip-audit` scanner reads PyPI's advisory
database, fails on known vulnerabilities or unavailable results, and saves JSON
reports and pinned version lists as Actions artifacts. The project's own distribution
is omitted because the public PyPI name belongs to a different project. Packaging
utilities are upgraded to patched minimum versions (pip >= 26.2, setuptools >= 84.1.0)
prior to resolving runtime dependencies.
This is a Python-package advisory scan, not a Debian system-package scan, native
library audit, SBOM attestation or security certification. Dependency versions and
base image contents can change; review findings on every release.
