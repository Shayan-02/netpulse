# Security Policy

NetPulse 0.x is an early alpha and is not a security audit or hardened enterprise NMS.

## Deployment guidance

- Write API calls require the `X-NetPulse-Request: 1` header; do not enable permissive CORS at a reverse proxy.
- Restrict outbound access as needed for your authorized monitoring scope. HTTP redirects are not followed.

- Keep the service bound to `127.0.0.1` unless remote access is intentionally configured.
- Enable a unique password of at least 16 ASCII characters before allowing access from another machine.
- Use HTTPS through a trusted reverse proxy for remote access; HTTP Basic credentials are not encrypted by HTTP itself.
- Restrict access to trusted administrators. A user who can add HTTP targets can cause the server to make requests to those destinations.
- Monitor only systems for which you have explicit authorization.
- Do not commit `.env`, database files, credentials, internal topology exports, or customer data.
- Keep the operating system and Python dependencies updated.

## Reporting a vulnerability

Do not publish exploitable details in a public issue. If private vulnerability reporting is enabled for the repository, use it. Otherwise open a minimal issue asking for a private reporting channel without including exploit details.

### 0.3.0 preview controls

Enable authentication and explicit destination scope; use an HTTPS reverse
proxy and a network firewall restricting outbound monitor traffic. The scope
policy pins resolved addresses and rejects unresolved or out-of-scope targets.
The policy intentionally supports authorized private ranges. The webhook
endpoint is separately provisioned by the administrator. Preserve its secret
and configure a controlled destination. Cookies are Secure by default.
Passwords are hashed with Argon2id and session/API token values are stored as
digests. Audit logs and the SQLite database contain sensitive operational
metadata; protect and back them up. The in-process login limiter is not a
distributed rate limiter; apply appropriate reverse-proxy controls as well.

### Credential and container hardening

- The standalone image requires authentication by default and defaults to loopback-only
  probe scope; Compose still requires an explicitly configured authorized CIDR list.
  Explicitly setting a completely empty scope outside Compose is legacy local development
  behavior, not a production egress boundary. Never expose an unauthenticated service.
- Browser sessions and password authentication can manage accounts and mint API tokens;
  API tokens cannot change account credentials or mint new tokens, and may only list or
  revoke their own token. Use the least privileged role and short expiration.
- Credential verification reserves one of five slots per client address in a 60-second
  window *before* password/factor work, with a global cap of eight concurrent verifications
  per process. Successful verifications release the slot. Apply proxy-level limits and
  configure trusted forwarding addresses; this is not distributed abuse protection.
- Configuration validation errors omit raw input values to avoid leaking secrets at startup.
- Dynamic responses (including topology, documentation and account data) use no-store.
  Swagger UI still loads external assets; restrict or block the docs routes if your
  deployment must avoid third-party scripts. The dashboard itself is local.
- The release PR workflow checks an actual `--network none` container using only
  synthetic accounts and loopback HTTP. It verifies authorization, MFA, revocation,
  permitted and denied monitoring, and database survival after restart. This is not a
  production penetration test, dependency vulnerability scan or security certification.
