# Account security and notification integrations

## TOTP MFA

Optional per-user MFA is enabled through a deployment-level encryption key.
Generate a key in a trusted local shell after installing NetPulse:

```console
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Store the output as `NETPULSE_MFA_KEY` in protected configuration, not Git.
Keep a protected, separately backed-up copy of the key and database; database
backups alone cannot restore MFA. Losing or replacing the key prevents affected
accounts from signing in, including with recovery codes. There is no key rotation
or administrator MFA reset API in this preview.

1. Sign in over HTTPS (or loopback HTTP for development).
2. Open **Account security**, enter your password and start setup.
3. Within 10 minutes, enter the displayed setup key manually in a TOTP authenticator (6 digits,
   30-second period). Enter a fresh code and confirm.
4. Save the eight recovery codes securely; they are displayed only once.
5. Sign in again with the password and a fresh code or unused recovery code.
   The enrollment confirmation code cannot be reused.

Disabling MFA requires a current password and an unused factor. Enabling or
disabling revokes all existing sessions and API tokens for the account. HTTP
Basic is rejected for MFA-enabled accounts; create expiring scoped API tokens
from a browser session instead. API tokens are bearer credentials and do not
prompt for a second factor on every request. Keep them protected and revoke
them when no longer needed. Bearer API tokens cannot create accounts, change account
credentials or mint tokens, including administrator-scoped API tokens. A bearer token
can only list or revoke itself; browser/password credentials manage the user's tokens.

The TOTP seed is encrypted with Fernet and bound to the user ID. Recovery codes
are high-entropy random values stored as SHA-256 digests. Both TOTP step reuse
and recovery-code reuse are rejected; one adjacent time step is allowed for
clock skew. Keep accurate server time. MFA is not phishing-resistant and is
not a substitute for HTTPS, network restrictions and proxy rate limiting.

## Notifications

Enable any combination of:

| Channel | Environment variables (all NETPULSE_ prefixed) |
| --- | --- |
| Webhook | WEBHOOK_URL (HTTPS), optional WEBHOOK_SECRET |
| Telegram | TELEGRAM_TOKEN, TELEGRAM_CHAT_ID |
| Email | SMTP_HOST, SMTP_PORT, SMTP_MODE (tls or starttls), SMTP_FROM, SMTP_TO; optional SMTP_USERNAME and SMTP_PASSWORD together |

Use a dedicated bot, authorized chat and authorized SMTP recipient. Never
commit provider credentials. Email defaults to implicit TLS on port 465;
STARTTLS must be explicit and use the provider's appropriate port. TLS
certificate checks are mandatory. Direct integrations send an event type,
target ID/name and event time; review these disclosures before enabling them.
SMTP and Telegram are not tested using real credentials in the unit suite.

Each incident queues an independent job per enabled channel. Jobs retry up to
five total attempts with exponential backoff; successful HTTP delivery or
SMTP acceptance is not a guarantee of human receipt. Delivery is at least once
and duplicates are possible. Temporarily disabled channels retain pending
jobs; changing a destination can deliver old queued events to the new recipient,
so drain or review the queue before reconfiguration. Single-instance operation is
required; there is no distributed delivery lease.
