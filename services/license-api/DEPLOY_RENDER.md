# Zero-cost Test Deployment: Render Free + Neon Free

This setup is intended for development and end-to-end Test Mode validation without a monthly hosting bill.

## Architecture

```text
KenjiBalance Desktop
        |
        v
Render Free Web Service
        |
        v
Neon Free PostgreSQL
```

Render hosts the FastAPI service and provides the public HTTPS URL. Neon provides persistent PostgreSQL without Render's 30-day free-database expiration.

## Limitations

This is **not** the recommended production setup.

- Render Free can spin down after inactivity, so the first request after idle may be slow.
- Free services have usage limits.
- Neon Free also has compute/storage limits.
- Move to paid always-on hosting before a commercial launch if reliability requires it.

## 1. Create the Neon database

Create a Neon Free project named `kenjibalance-license`.

Copy its PostgreSQL connection string. Store it as:

```text
DATABASE_URL=<Neon connection string>
```

Do not commit it to Git.

The License API accepts ordinary `postgresql://...` URLs and normalizes them to the psycopg SQLAlchemy driver automatically.

## 2. Create the Render Blueprint

Connect the `jamil885/kenjibalance` repository and use branch:

```text
feat/license-api-foundation
```

Render reads the root `render.yaml` and creates a **Free** web service only.

## 3. Secrets Render will request

Enter these in Render, not GitHub and not chat:

- `DATABASE_URL` — Neon connection string.
- `LEMONSQUEEZY_API_KEY` — Lemon Squeezy Test Mode API key.
- `LEMONSQUEEZY_WEBHOOK_SECRET` — random webhook secret.
- `SIGNING_PRIVATE_KEY_B64` — generated locally.
- `LICENSE_ENCRYPTION_KEY` — generated locally.
- `RESEND_API_KEY` — Resend key.
- `EMAIL_FROM` — verified Resend sender.

Render generates the HMAC peppers itself.

## 4. Public Test Mode IDs already configured

```text
LEMONSQUEEZY_STORE_ID=493513
LEMONSQUEEZY_PRODUCT_ID=1424921
LEMONSQUEEZY_VARIANT_ID=2225545
LEMONSQUEEZY_EXTRA_DEVICE_VARIANT_ID=2225565
LEMONSQUEEZY_TEST_MODE=true
EXTRA_DEVICE_PRICE_MINOR=5000
```

## 5. Verify deployment

After deploy, open:

```text
https://<render-host>/health
https://<render-host>/ready
```

Both should return HTTP 200.

The container applies Alembic migrations automatically before starting the API.

## 6. Lemon Squeezy webhook

Create the Test Mode webhook:

```text
https://<render-host>/v1/webhooks/lemonsqueezy
```

Subscribe to:

- `order_created`
- `order_refunded`

Use the exact same webhook secret stored in Render.

## 7. Desktop build variables

After the API URL is stable, add these GitHub Repository Variables:

```text
KENJIBALANCE_LICENSE_API_URL=https://<render-host>
KENJIBALANCE_LICENSE_PUBLIC_KEY_B64=<public signing key generated locally>
```

The public signing key is safe to embed in the desktop app. Never expose the private signing key.
