# ADR 0009 — Open-item status gives overdue precedence over partial payment

Status: Accepted

## Context

Receivables and payables expose four user-facing states: pending, partially paid, paid and overdue. A document may be both partially paid and past its due date, so a deterministic precedence is required.

## Decision

Status is derived, not stored independently. The precedence is:

1. `paid` when outstanding amount is zero;
2. `overdue` when outstanding amount is positive and the due date has passed;
3. `partially_paid` when some amount has been paid but the item is not overdue;
4. `pending` otherwise.

Paid and outstanding amounts remain visible separately, so `overdue` does not hide that an item received partial payments.

## Consequences

- Aging attention is not lost merely because an item has a partial payment.
- Status cannot become stale relative to the current date or payment history.
- Reporting can still segment by paid amount independently from status.
