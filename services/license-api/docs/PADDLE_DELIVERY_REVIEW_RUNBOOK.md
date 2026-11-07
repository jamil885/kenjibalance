# Paddle license email: manual review procedure

This procedure applies only to a delivery already in `REVIEW_REQUIRED`.
It is a quarantine-resolution process, **not** a resend mechanism.

## When a delivery enters review

A timeout, connection reset, missing provider response, or stale `SENDING`
reservation does not prove that Nitrosend rejected the message. Do not reset
the row to `PREPARED`, delete it, change its delivery ID, or send with a new
idempotency key.

## Resolve a message confirmed accepted by Nitrosend

1. Keep all Paddle execution and email-delivery flags disabled while reviewing.
2. Find the delivery UUID using the approved, access-controlled database
   operations process. Do not copy recipient addresses or license keys into
   tickets or chat.
3. In Nitrosend Activity, search for the exact send using the stable
   idempotency key `kenjibalance-license-<delivery UUID>`. If it is ambiguous,
   ask Nitrosend support to confirm the outcome. A generic campaign status or
   an unrelated message is not evidence.
4. Record the provider message ID and a support case or dashboard evidence
   reference. Do not store API keys, recipient addresses, or license content
   in the evidence reference.
5. Apply the explicit Sandbox-only operator command below. It changes the
   local record to `SENT`; it does not call Nitrosend or send any email.

```powershell
python -m app.services.paddle_delivery_review --delivery-id <DELIVERY_UUID> --provider-message-id <NITROSEND_MESSAGE_ID> --evidence-reference "Nitrosend case <CASE_ID>" --operator "<OPERATOR_ID>"
```

The command is read-only unless both `--execute` and `--confirm-sent` are
provided. Only use those flags after independently confirming that Nitrosend
accepted this exact message:

```powershell
python -m app.services.paddle_delivery_review --delivery-id <DELIVERY_UUID> --provider-message-id <NITROSEND_MESSAGE_ID> --evidence-reference "Nitrosend case <CASE_ID>" --operator "<OPERATOR_ID>" --execute --confirm-sent
```

The command records reviewer, timestamp, provider message ID, evidence
reference, and `CONFIRMED_SENT`. It is intentionally unable to move a
delivery back to `PREPARED` or trigger a send.

## If Nitrosend confirms no message was accepted

Do not use this command. Leave the delivery in `REVIEW_REQUIRED` and escalate
to the project maintainer for a separately reviewed recovery plan. Nitrosend
documents stable idempotency keys for retries of the same payload, but its
public guidance does not specify a retention period for those keys. Therefore
this project does not assume that a delayed retry is safe indefinitely.

## If the outcome remains unknown

Leave the record quarantined. Do not retry. Preserve the support case and
revisit only when the provider supplies conclusive evidence.

## Scope and safety

- This tool is restricted to Paddle Sandbox and Nitrosend configuration.
- It never sends email and never changes `REVIEW_REQUIRED` to `PREPARED`.
- Production resolution is intentionally unsupported until a separately
  approved operational process and audit trail are established.
- The migration adding review audit fields must be applied through the normal
  reviewed deployment process; do not run it directly against production.
