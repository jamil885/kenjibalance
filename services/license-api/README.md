# Kenji License API

Licensing, trial and device-entitlement service for KenjiBalance.

## Implemented

- PostgreSQL + SQLAlchemy + Alembic.
- One-time 14-day trial keyed by verified email and device.
- HMAC-derived identifiers; raw OS machine identifiers are never persisted.
- Six-digit OTP verification with expiry, resend cooldown and attempt limits.
- Ed25519-signed short-lived trial leases bound to the originating device.
- Lemon Squeezy perpetual-license activation, validation and deactivation.
- Two base device activations per license.
- Secure remote device replacement using an OTP sent to the purchase email.
- $50 extra-device checkout with signed/idempotent webhook processing.
- Perpetual signed desktop certificates for paid offline access.
- Resend email delivery in production.
- `/health` liveness and `/ready` PostgreSQL readiness endpoints.

## Local setup

```bash
cd services/license-api
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env
python scripts/generate_secrets.py
# Copy the generated values into .env
docker compose up -d postgres
alembic upgrade head
uvicorn app.main:app --reload
```

API docs: `http://127.0.0.1:8000/docs`.

## Lemon Squeezy test mode

Use an API key created in Lemon Squeezy Test mode together with the IDs of the test-mode store, product and variants.

```text
LEMONSQUEEZY_TEST_MODE=true
EXTRA_DEVICE_PRICE_MINOR=5000
```

The base checkout is restricted to `LEMONSQUEEZY_VARIANT_ID`. The extra-device checkout is restricted to `LEMONSQUEEZY_EXTRA_DEVICE_VARIANT_ID` and forces a custom price of 5000 cents ($50). Incoming order webhooks must have the same test/live mode as the service.

When going live, switch to the separate Live-mode API key, webhook and live product IDs, then set `LEMONSQUEEZY_TEST_MODE=false`.

## Webhook

Configure the `order_created` event to:

```text
https://<license-api-host>/v1/webhooks/lemonsqueezy
```

The service validates Lemon Squeezy's `X-Signature` HMAC-SHA256 before processing the event.

## Desktop release configuration

Production installers embed two GitHub repository variables at build time:

```text
KENJIBALANCE_LICENSE_API_URL=https://<license-api-host>
KENJIBALANCE_LICENSE_PUBLIC_KEY_B64=<Ed25519 public key>
```

The release-candidate workflow fails before packaging if either is missing or if the API URL is not HTTPS. The matching Ed25519 private key remains backend-only.

## Production backend variables

Do not commit real values. Supply them through the deployment platform:

```text
ENVIRONMENT=production
DATABASE_URL=...
EMAIL_HASH_PEPPER=...
DEVICE_HASH_PEPPER=...
OTP_PEPPER=...
SIGNING_PRIVATE_KEY_B64=...
LICENSE_KEY_PEPPER=...
LICENSE_ENCRYPTION_KEY=...

EMAIL_DELIVERY=resend
RESEND_API_KEY=...
EMAIL_FROM=...

LEMONSQUEEZY_API_KEY=...
LEMONSQUEEZY_WEBHOOK_SECRET=...
LEMONSQUEEZY_STORE_ID=...
LEMONSQUEEZY_PRODUCT_ID=...
LEMONSQUEEZY_VARIANT_ID=...
LEMONSQUEEZY_EXTRA_DEVICE_VARIANT_ID=...
LEMONSQUEEZY_TEST_MODE=false
EXTRA_DEVICE_PRICE_MINOR=5000
CHECKOUT_REDIRECT_URL=...
```

## Trial contract

The first successful verification creates one trial for that normalized email and device. Reinstalling on the exact same device with the same verified email can recover only the remaining time of an active trial; it never resets the original start or expiry. An expired trial cannot be recovered.

## Privacy boundary

The licensing service receives licensing metadata only. Financial transactions, balances, accounting records, backups and business documents are not sent to this service.
