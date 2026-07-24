# Secrets Policy

Secrets must not be committed to this repository.

## Never Commit

- API keys, tokens, passwords, private keys, session cookies, recovery codes, or OAuth client secrets.
- Real `.env` files.
- Database dumps containing private or credential-bearing data.
- Production certificates or key material.

## Allowed

- `.env.example` with placeholder names and empty values.
- Documentation describing where a secret will be configured later.
- Secret references by variable name only.

## Handling Exposure

If a secret is found, stop work, do not copy it into reports, and rotate it through the owning provider or account. Treat git history as exposed until proven otherwise.
