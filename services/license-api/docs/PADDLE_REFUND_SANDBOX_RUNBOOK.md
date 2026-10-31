# Paddle Refund Sandbox — controlled end-to-end validation

## Scope and separation
- Development branch: `feat/paddle-live-production`. No production deployment or real payments.
- Existing Paddle Sandbox service, Neon test DB and active purchase/email cron jobs must remain unchanged until a separately approved test deployment.
- Existing Sandbox checkout purchase flow is confirmed separately; new refund routes are **not** available on its older deployed branch until deliberately deployed.
- Use a disposable Sandbox transaction and license. Never refund a customer or an existing license needed for other tests.
- Never share API keys, worker tokens, email hashes or license keys in tickets or terminal output.

## Preconditions (operator)
1. Finish local pytest suite on development branch.
2. Ensure an isolated test deployment runs the exact new branch and targets the isolated `kenjibalance_paddle_test` DB, with `PADDLE_SANDBOX=true`, Sandbox API key, webhook signing secret, and correct Paddle webhook destination.
3. Do **not** reuse the current Sandbox Render service or point live Render to a test database.
4. Verify that `PADDLE_WORKER_HTTP_ADJUSTMENTS_ENABLED` defaults to false. Only enable for the isolated refund test, after confirming the webhook and DB belong to the test environment.
5. Confirm webhook notification destination subscribes to `adjustment.created` **and** `adjustment.updated`.
6. Confirm a dedicated, completed Sandbox test transaction has already provisioned the correct local Paddle license.

## Validation without real money
1. Record the disposable transaction ID (`txn_...`) and local license/device states privately.
2. Request a **full** refund for that transaction using the Paddle Sandbox dashboard (not Live). Do not automate financial actions in production.
3. Confirm the signed `adjustment.created` webhook is recorded as `RECEIVED` or `REVIEW_REQUIRED` while the provider reports `pending_approval`. No license revoked yet.
4. Wait for Paddle's Sandbox approval (typically within a ten-minute cycle) and verify the `adjustment.updated` webhook arrives.
5. Execute the isolated adjustment worker once via the existing authenticated internal endpoint with its feature flag enabled. Review result and DB states; no email delivery is needed.
6. Confirm the Paddle license status becomes `REFUNDED`, active devices are marked `REVOKED`, and the processed webhook is `PROCESSED`.
7. Run the worker a second time and verify no further revocations or negative device limits. Confirm `/adjustments/preview` shows expected aggregate status.
8. Repeat separately for a disposable $50 extra-device test transaction, confirming **exactly one** device slot is removed and overflow devices revoked.
9. Exercise partial refund and rejected adjustment paths separately; they must remain for manual review and not auto-revoke.
10. Turn off test execution flags, record the results, and keep Live checkout disabled.

## Stop conditions
- Unexpected notification destination or environment/DB mismatch.
- Paddle API reports an adjustment that differs from the expected transaction.
- Worker returns 5xx, event stays indefinitely RECEIVED, unexpected checkout payment occurs, or device count is inconsistent.
- Any request requires switching the existing working Sandbox service branch without explicit operator approval.

## Remaining checks before Live
- Review Paddle adjustment action/status/type behavior against real Sandbox payloads.
- Verify Live refunds and disputes webhook subscription and replay handling.
- Confirm monitoring and handling of REVIEW_REQUIRED queue.
- Test cross-transaction and concurrent worker safety.
- Confirm browser checkout, fulfillment and email delivery complete end-to-end.
- Never enable `PADDLE_CHECKOUT_ENABLED` on Live until these tests pass.
