# Paddle Refund Sandbox — controlled end-to-end validation

**Scope: Sandbox only.** No production deployment, Live payment, or Live worker execution is authorized by this runbook.

Last reconciled: 2026-11-06.

## Scope and environment separation

- Development branch: `feat/paddle-live-production`. The new refund/adjustment routes and worker code are present there.
- The existing Paddle Sandbox Render service, its current deployed branch, its Neon Sandbox database/branch, and its scheduled jobs must remain unchanged unless a separate test deployment/change is explicitly approved.
- The current Live candidate is Render service `kenjibalance-1`, deployed from `feat/paddle-live-production` at commit `6b8b6bec7622cd34d484c6ef0a28d1ea3577defc`, with Live Neon database `neondb`. Never point it at a Sandbox database or use it to process Sandbox refunds.
- Do not create a third Render service for this test. Do not switch the existing working Sandbox service to the development branch as an implicit part of this procedure.
- Local PostgreSQL database `kenjibalance_paddle_test` was used for local refund/reconciliation tests and the real advisory-lock concurrency test. It is not the Neon Sandbox database.
- The separate Neon Sandbox environment was used for the already completed Sandbox purchase → webhook → license → NitroSend email → activation E2E. Preserve that environment and do not repeat that completed flow unnecessarily.
- Before any refund E2E, privately verify the exact Neon Sandbox branch/database, the test runtime's database target, the Paddle Sandbox account, and the webhook notification destination. Do not infer the Neon database identity from the local database name.
- Use only a disposable Sandbox transaction/license created for this test. Never refund a customer transaction or a license needed by other tests.
- Never share API keys, webhook secrets, worker tokens, email hashes, transaction IDs, or license keys in tickets or chat/terminal output.

## Evidence already completed (do not confuse with Sandbox refund E2E)

1. The local automated refund integration tests passed. The webhook signature path is exercised, but Paddle HTTP API responses are mocked.
2. The local adjustment reconciliation tests passed, including pending/manual-review and API-outage cases.
3. The local adjustment verification tests passed for approved full refund/chargeback and rejected, pending, reverse, partial, and warning cases.
4. A real two-connection PostgreSQL advisory-lock exclusion/release test passed against local PostgreSQL 16.4 and database `kenjibalance_paddle_test`.
5. The separate Sandbox purchase-to-license/email/activation E2E was already completed.

These results validate application logic and local database locking. They do **not** prove that real Paddle Sandbox adjustment webhooks, provider approval transitions, or the new deployed adjustment worker have completed an end-to-end refund.

## Preconditions for a refund E2E

1. Finish the local test suite on the exact development branch and confirm a clean working tree.
2. Select a safe runtime that executes the exact new branch and connects only to the verified isolated Neon Sandbox database/branch. A local API can be used only if its webhook can be delivered safely to that runtime and all provider/database identities are confirmed. The local PostgreSQL test database alone is insufficient for a provider-webhook E2E.
3. Do not repurpose the current Live service or point Live Render at a Sandbox database.
4. Do not switch the existing Sandbox Render service branch or alter its scheduled jobs without separate explicit approval. If no safe runtime exists without doing so, stop and document the blocker rather than improvising or creating another paid service.
5. Confirm `PADDLE_SANDBOX=true`, the Sandbox API key, the Sandbox webhook signing secret, the correct Sandbox notification destination, and the isolated Neon Sandbox database target. Verify privately; never print secrets.
6. Confirm `PADDLE_WORKER_HTTP_ADJUSTMENTS_ENABLED` defaults to false. Enable it only in the isolated test runtime, after confirming the webhook and database belong to the Sandbox test environment.
7. Confirm the Sandbox notification destination subscribes to both `adjustment.created` and `adjustment.updated`.
8. Confirm a dedicated completed Sandbox test transaction has already provisioned the expected local/Neon Sandbox Paddle license and device state.

## Validation without real money

1. Create or select a disposable Sandbox transaction specifically for this test. Record its transaction ID and initial license/device state privately.
2. Request a **full refund** for that transaction using the Paddle Sandbox dashboard only.
3. Confirm the signed `adjustment.created` webhook is recorded as `RECEIVED` or `REVIEW_REQUIRED` while Paddle reports `pending_approval`. No license or device should be revoked yet.
4. Wait for Sandbox approval and verify that `adjustment.updated` arrives with the approved state. Do not assume a fixed approval interval.
5. Execute the isolated adjustment worker once through the authenticated internal endpoint, with only the Sandbox test flag enabled. Review the response and database state; no email delivery is needed for refund processing.
6. Confirm the expected license becomes `REFUNDED`, active devices become `REVOKED`, and the adjustment event becomes `PROCESSED`.
7. Run the worker a second time. Verify idempotency: no additional revocations, no negative device limits, and the expected aggregate result in `/adjustments/preview`.
8. Separately test a disposable extra-device purchase/refund. Confirm exactly one purchased device slot is removed and only the devices exceeding the resulting limit are revoked.
9. Separately test partial refund and rejected adjustment paths. They must remain in manual review and must not automatically revoke the license or devices.
10. Record sanitized outcomes and event state transitions without recording secrets or customer/license identifiers.
11. Turn off every test execution flag immediately after the test. Keep all Live flags OFF and Live checkout disabled.

## Stop conditions

- Unexpected notification destination, Paddle account, runtime, Neon branch/database, or environment mismatch.
- Paddle API reports an adjustment that does not match the disposable test transaction.
- Worker returns 5xx, an event remains indefinitely `RECEIVED`, a license/device is unexpectedly revoked, or a device limit becomes inconsistent.
- Any unexpected checkout/payment occurs.
- The procedure would require changing the existing working Sandbox service branch, changing its cron jobs, using the Live service, or creating a paid service without separate explicit approval.

## Remaining checks before Live

- Complete the real Sandbox full, extra-device, partial, and rejected adjustment scenarios above.
- Review actual Sandbox adjustment action/status/type payloads, retries, replay/idempotency, cross-transaction isolation, and concurrent-worker behavior.
- Verify Live refund/dispute webhook subscriptions and signature/replay handling separately; Sandbox evidence is not Live evidence.
- Confirm monitoring and the manual `REVIEW_REQUIRED` operating procedure.
- Confirm Live email sender configuration separately. The completed Sandbox email E2E is not proof of Live email configuration.
- Keep `PADDLE_CHECKOUT_ENABLED` and all other Live execution flags OFF until the release review is complete and each activation action has separate explicit approval.
