# Launch checklist

The project should be discoverable for what it actually does, not promoted as a
replacement for an enterprise NMS. The following metadata is proposed for
maintainer review when the preview is merged.

**GitHub description**: Lightweight self-hosted network and service monitoring with a FastAPI dashboard, outage history, and dependency correlation.

**Suggested GitHub topics (only actual capabilities)**:

`network-monitoring`, `uptime-monitoring`, `fastapi`, `self-hosted`, `network-operations`,
`devops`, `observability`, `sqlite`, `snmp`, `python`, `docker`, `monitoring`.

- Upload a reviewed social preview using the project's original identity; use the
  checked-in dashboard screenshot as product evidence.
- The standalone demo is prepared in `docs/demo/index.html`. Serve `docs/demo/`
  under GitHub Pages or another static host after approval. No backend, CDN,
  telemetry or network access is required. Test the final public URL before
  adding it to the README. Do not advertise a live URL until it is deployed.
- Link the demo and verified GHCR package after the release; avoid the unrelated
  [public PyPI package named netpulse](https://pypi.org/project/netpulse/).
- Pin the repository on the maintainer profile after review.
- Select a few focused starter issues (documentation, controlled probe fixtures,
  accessibility) and keep CONTRIBUTING and SECURITY visible.
- Share the release with relevant developers/operators only after testing; include
  one clear use case, actual setup instructions, and benchmark limitations. Do not
  buy or exchange stars. Collect user installation feedback and fix real friction.
- Measure organic engagement from GitHub traffic, meaningful issues and repeat
  contributors rather than promising a particular star count.

The repositories' About fields and social preview are settings, not branch files.
This document does not modify them or publish any announcement.
