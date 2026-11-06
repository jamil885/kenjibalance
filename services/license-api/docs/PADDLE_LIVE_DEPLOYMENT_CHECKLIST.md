# KenjiBalance — Paddle Live deployment checklist (no activation)

**Status: PREPARATION ONLY.** This document records the current deployment and validation state. It does not authorize a deployment, migration, payment, email, worker execution, or activation of any feature flag.

Last reconciled: 2026-11-06.

## Current architecture and isolation

- Keep the root `render.yaml` and the existing Lemon Squeezy API untouched.
- Keep the existing Paddle Sandbox Render service, its Neon Sandbox database/branch, and its scheduled jobs untouched.
- The current Paddle Live candidate is the existing Render service `kenjibalance-1`; do not create a third Render service.
- The deployed Live candidate branch is `feat/paddle-live-production`. The validated deployment is commit `6b8b6bec7622cd34d484c6ef0a28d1ea3577defc` (PR #6).
- The Live database configured for the candidate is the Neon database `neondb`, on the direct Neon host `ep-holy-cell-b7mvtylw.c-13.us-east-1.aws.neon.tech`. The worker lock uses the explicit Live database-name and host pins. Do not substitute the pooler host for the advisory-lock connection.
- The local PostgreSQL database `kenjibalance_paddle_test` is a separate local test database. It is not the Live database and must not be described as the Neon Sandbox database.
- The Neon Sandbox environment used for the previously completed Sandbox purchase-to-license/email/activation test is separate from the local PostgreSQL test database and from the Live target. Preserve its current configuration. Verify its exact branch/database identity privately before any future refund test; do not infer it from the database name used locally.
- Verify service, branch, database, account, and permissions privately in their respective dashboards. Never paste connection strings, API keys, webhook secrets, or worker tokens into tickets or chat.

## Live environment variables — set in Render, never in Git

- `ENVIRONMENT=production`
- `LICENSING_PROVIDER=paddle`
- `DATABASE_URL`: Live Neon URL for database `neondb`; keep credentials private.
- `PADDLE_SANDBOX=false`
- `PADDLE_LIVE_DATABASE_NAME=neondb`
- `PADDLE_LIVE_DATABASE_HOST=ep-holy-cell-b7mvtylw.c-13.us-east-1.aws.neon.tech` (direct host, not pooler)
- `PADDLE_API_KEY`: Live secret API key, never the client-side token.
- `PADDLE_WEBHOOK_SECRET`: signing secret for the separate Live notification destination.
- `PADDLE_MAIN_PRODUCT_ID=pro_01m5x9bva085jsj7camy5yqtdw`
- `PADDLE_MAIN_PRICE_ID=pri_01m5x9ebshg481jxas9tt2jyzx`
- `PADDLE_EXTRA_DEVICE_PRODUCT_ID=pro_01m5x9k5enkexc8dnayr5zayfk`
- `PADDLE_EXTRA_DEVICE_PRICE_ID=pri_01m5x9mc4vxgwftjqs7k7cht9b`
- `PADDLE_CHECKOUT_ALLOWED_HOST=kenjinexa.kesug.com`
- `PADDLE_WORKER_HTTP_SECRET`: independent secret, at least 32 characters.
- `EMAIL_HASH_PEPPER`, `DEVICE_HASH_PEPPER`, `OTP_PEPPER`, `SIGNING_PRIVATE_KEY_B64`, `LICENSE_KEY_PEPPER`, `LICENSE_ENCRYPTION_KEY`: durable production secrets. Preserve secure backups; do not regenerate after issuing licenses.
- `EMAIL_DELIVERY`: validated production mail provider, provider key, and verified sender configured privately.

## Execution flags — keep OFF until separately approved

- `PADDLE_CHECKOUT_ENABLED=false`
- `PADDLE_LIVE_PROCESSING_ENABLED=false`
- `PADDLE_WORKER_HTTP_EXECUTE_ENABLED=false`
- `PADDLE_WORKER_HTTP_DELIVERY_ENABLED=false`
- `PADDLE_WORKER_HTTP_ADJUSTMENTS_ENABLED=false`
- `PADDLE_WORKER_HTTP_RECONCILE_ENABLED=false`
- `PADDLE_CLOUD_WORKER_ENABLED=false` unless a separate worker is explicitly approved.

As of 2026-11-06, the operator reported that all Live execution flags are OFF and scheduled jobs are disabled. Recheck privately immediately before any release action; this note is not a substitute for a fresh check.

## Validation evidence as of 2026-11-06

- Render deployment of commit `6b8b6bec7622cd34d484c6ef0a28d1ea3577defc` was confirmed. `/health` returned `ok` and `/ready` returned `ready`.
- Live Neon migration state was checked at `0005_paddle_delivery_started`; the `sending_started_at` column was present and no rows were in `SENDING` at the time of inspection.
- Local PostgreSQL `kenjibalance_paddle_test` was reachable (PostgreSQL 16.4). The real two-connection advisory-lock exclusion/release test passed there.
- Automated refund/reconciliation/verification tests passed, but their Paddle HTTP API responses are mocked. They do **not** establish a real Paddle Sandbox refund E2E.
- The Sandbox purchase → signed webhook → license creation → NitroSend email → activation flow was already completed separately. Do not repeat it as a prerequisite unless a later code change invalidates that evidence.

## Remaining release gates

1. Complete a controlled, disposable Paddle Sandbox refund E2E using the new adjustment routes: full refund pending/approval/update, worker processing, idempotent second run, and final license/device states.
2. Separately verify extra-device refund behavior (exactly one slot removed), partial refund, and rejected adjustment/manual-review behavior against real Sandbox payloads.
3. Identify a safe runtime for the new refund routes without changing the existing working Sandbox Render service and without creating another Render service. A local test against the local PostgreSQL database alone cannot receive Paddle webhooks or prove provider E2E. Do not proceed until the test runtime, webhook destination, and isolated Neon Sandbox database identity are verified privately.
4. Review actual Sandbox adjustment action/status/type payloads and confirm retry, replay, cross-transaction, and concurrent-worker safety.
5. Verify Live webhook subscriptions for the required transaction and adjustment/dispute events, signature verification, and replay/idempotency behavior.
6. Confirm production email sender configuration and a safe non-financial delivery check. The completed Sandbox email test does not by itself validate Live sender configuration.
7. Confirm monitoring, scheduling/ownership of worker execution, and the manual `REVIEW_REQUIRED` operating procedure. Do not add a paid Render service without a separate decision.
8. Confirm the approved Paddle Live domain and Default Payment Link `https://kenjinexa.kesug.com/`; the landing page must continue to have no enabled purchase button until release approval.
9. Perform an explicit release review. Any decision to enable a flag requires separate, specific approval for that action.

## Smoke checks with payment flags OFF

- The current service has already passed `/health` and `/ready` on the recorded deployment. Recheck after any later deployment.
- Verify checkout creation is rejected while disabled and worker execution endpoints remain gated, using safe non-financial requests.
- Never create a real Live transaction as a smoke test.
- Do not deploy, migrate, enable flags, execute workers, or send real customer email as part of this checklist without separate explicit approval.

## Known limitations

- Code-level database name/host pins protect the worker lock target but cannot prove Neon account/project separation or Render environment correctness. Verify those in the provider dashboards without exposing credentials.
- A static test, mocked Paddle API response, successful health check, or migration version is not proof of real Live payment/refund readiness.
