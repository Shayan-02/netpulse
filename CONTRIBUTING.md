# Contributing

Thanks for helping improve NetPulse.

1. Open an issue describing the use case and expected behavior.
2. Fork the repository and create a focused feature branch.
3. Install development dependencies: `python -m pip install -e '.[dev]'`.
4. Add tests. Network tests must use mocks or controlled local fixtures; do not rely on public hosts.
5. Run `ruff check .` and `pytest -q`.
6. Update documentation and open a pull request with verification details.

## Engineering principles

- Monitor only systems the operator owns or is explicitly authorized to monitor.
- Do not add broad network discovery or port scanning without a separately reviewed design.
- Never use shell interpolation for target values; validate inputs and pass arguments directly.
- Keep secrets out of logs, reports, tests, and commits.
- Keep the dashboard bound to loopback by default. Document authentication and transport-security implications for remote access.
- Keep diagnostic messages concise and avoid leaking credentials or full exception text.
