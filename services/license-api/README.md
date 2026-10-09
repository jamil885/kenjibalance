# Kenji License API

Private licensing/trial backend for KenjiBalance.

## Scope of this foundation

Implemented now:

- PostgreSQL + SQLAlchemy + Alembic foundation.
- One-time 14-day trial by verified email **and** device.
- HMAC-derived identifiers; raw OS device IDs are never stored.
- Six-digit email OTP flow with TTL, attempt limit, and resend cooldown.
- Short-lived signed trial leases using Ed25519.
- Trial refresh driven by server time; expired trials are permanently ineligible.
- Database models reserved for paid licenses, devices, extra-device purchases, and webhook idempotency.

Not enabled yet:

- Lemon Squeezy activation/checkout/webhooks.
- Lemon Squeezy activation/checkout/webhooks.

## Local setup

```bash
cd services/license-api
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env
python scripts/generate_secrets.py
# Copy the printed values into .env
docker compose up -d postgres
alembic upgrade head
uvicorn app.main:app --reload
```

API docs: `http://127.0.0.1:8000/docs`

## Trial contract

A trial is granted only when neither the normalized email hash nor the device hash has appeared in `trials` before. The database has unique constraints on both values, so concurrent requests cannot create a second trial.

The trial lasts exactly 14 calendar days from server time. The app receives a short-lived Ed25519-signed lease (6 hours by default). Once a lease cannot be refreshed, the desktop client must block trial access until a paid license is activated.

## Device digest

The desktop app should derive a local digest from a stable OS identifier, then send only the digest to this service. The service HMACs that digest again with a server-only pepper before persistence.

## Production rule

`EMAIL_DELIVERY=console` is rejected in production. Set `EMAIL_DELIVERY=resend`, `RESEND_API_KEY`, and a verified `EMAIL_FROM` sender before deployment.
