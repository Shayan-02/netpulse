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
