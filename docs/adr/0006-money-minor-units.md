# ADR 0006 — Ledger money uses integer minor units

Status: Accepted

## Decision

Ledger debit and credit values use signed 64-bit integer minor units, never binary floating point. Domain accumulation uses checked arithmetic and fails on overflow.

## Consequences

- USD/Balboa cents are exact.
- Equality of debit and credit is deterministic.
- The UI converts decimal input to minor units and rejects values outside JavaScript's safe-integer range before IPC.
- Foreign-currency rates and original-currency representation will use an explicit decimal policy when multi-currency posting is introduced.
