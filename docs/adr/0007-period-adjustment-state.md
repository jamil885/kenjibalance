# ADR 0007 — Closed-period corrections use `adjustment_only`

Status: Accepted

## Context

Ledgeria must block normal edits in periods that have left ordinary operation while still supporting controlled accounting corrections.

## Decision

Periods have three states: `open`, `adjustment_only`, and `closed`.

Allowed transitions are deliberately one-way with respect to ordinary posting:

- `open -> adjustment_only`
- `open -> closed`
- `closed -> adjustment_only`
- `adjustment_only -> closed`
- remaining in the current state

Once a period leaves `open`, it **cannot return to `open`**, either directly or indirectly. `adjustment_only` permits only adjustment and reversal entry kinds; ordinary entries remain blocked.

## Consequences

Normal operational posting cannot be re-enabled accidentally for a period that has entered correction/closure control. Corrections remain explicit and auditable. Authorization and audit policy around these transitions is hardened in Phase 7.
