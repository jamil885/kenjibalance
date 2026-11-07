# KenjiBalance — Paddle Live deployment checklist (no activation)

Status: PREPARATION ONLY. This document does not deploy or enable payment processing.

## Isolation
- Keep root `render.yaml` and existing Lemon Squeezy API untouched.
- Keep existing Paddle Sandbox Render service and branch untouched.
- Use a distinct Paddle Live Render web service, deployed only when explicitly approved.
- Production code branch: `feat/paddle-live-production`; verify exact commit before deploying.
- Production DB must be distinct Neon PostgreSQL database named `kenjibalance_paddle_prod`.
- Verify DB host, account and permissions privately. Never paste connection strings or API keys into issue trackers or chat.

## Intended environment variables — set in Render, never in Git
- `ENVIRONMENT=production`
- `LICENSING_PROVIDER=paddle`
- `DATABASE_URL`: dedicated `kenjibalance_paddle_prod` Neon URL
- `PADDLE_SANDBOX=false`
- `PADDLE_API_KEY`: Live secret API key, never Client-side Token
- `PADDLE_WEBHOOK_SECRET`: separate Live notification destination signing secret
- `PADDLE_MAIN_PRODUCT_ID=pro_01m5x9bva085jsj7camy5yqtdw`
- `PADDLE_MAIN_PRICE_ID=pri_01m5x9ebshg481jxas9tt2jyzx`
- `PADDLE_EXTRA_DEVICE_PRODUCT_ID=pro_01m5x9k5enkexc8dnayr5zayfk`
- `PADDLE_EXTRA_DEVICE_PRICE_ID=pri_01m5x9mc4vxgwftjqs7k7cht9b`
- `PADDLE_CHECKOUT_ALLOWED_HOST=kenjinexa.kesug.com`
- `PADDLE_WORKER_HTTP_SECRET`: new independent secret, length >= 32
- `EMAIL_HASH_PEPPER`, `DEVICE_HASH_PEPPER`, `OTP_PEPPER`, `SIGNING_PRIVATE_KEY_B64`, `LICENSE_KEY_PEPPER`, `LICENSE_ENCRYPTION_KEY`: new durable production secrets. Preserve backups; do not regenerate after issuing licenses.
- `EMAIL_DELIVERY`: validated production mail provider; configure provider key and verified sender privately.

## All execution flags OFF during initial deployment
- `PADDLE_CHECKOUT_ENABLED=false`
- `PADDLE_LIVE_PROCESSING_ENABLED=false`
- `PADDLE_WORKER_HTTP_EXECUTE_ENABLED=false`
- `PADDLE_WORKER_HTTP_DELIVERY_ENABLED=false`
- `PADDLE_WORKER_HTTP_ADJUSTMENTS_ENABLED=false`
- `PADDLE_WORKER_HTTP_RECONCILE_ENABLED=false`
- `PADDLE_CLOUD_WORKER_ENABLED=false` unless a separate cloud worker is explicitly approved.

## Pre-release gates
1. Finish isolated end-to-end full refund, partial refund/manual review, and extra-device refund in Paddle Sandbox.
2. Resolve any inconsistent refund action/status/type behavior and retry/lock issues revealed in the E2E test.
3. Confirm migrations apply to the dedicated Neon DB (not Sandbox or Lemon Squeezy DB).
4. Confirm expected Live webhook events are subscribed, signatures verified, and replay is idempotent.
5. Verify production email sender and license delivery using a safe non-financial workflow.
6. Confirm operational worker scheduling/monitoring and manual REVIEW_REQUIRED procedures. See [Paddle delivery review runbook](PADDLE_DELIVERY_REVIEW_RUNBOOK.md); production resolution remains disabled until separately approved.
7. Confirm approved Paddle Live Default Payment Link `https://kenjinexa.kesug.com/` and domain; the landing page has no enabled purchase button.
8. Perform explicit release review and approve turning each individual execution flag on only after all prerequisites pass.

## Smoke checks with payment flags off
- Deploy separate app only after user approval; verify `/health` and migration state.
- Verify public checkout rejects creation while disabled.
- Verify workers reject execution when disabled.
- Never create a real Live transaction as a smoke test.

## Known caveat
Code checks specific DB name and Neon hostname, but cannot prove DB account/project separation without external configuration review. A static code test is not a live deployment validation.
