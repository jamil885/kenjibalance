# Phase 2 — Accounting Engine

## Scope

Phase 2 introduces the accounting source of truth without implementing Operations, Banking, Fiscal or later-domain tables.

```text
React Accounting Workbench
          │
          ▼
      Tauri commands
          │
          ▼
ledgeria-accounting-application
          │
          ▼
ledgeria-accounting-domain
          │
          ▼ repository port
ledgeria-persistence-sqlite
          │
          ▼
        SQLite
```

The domain crate does not depend on Tauri or SQLite. The application crate owns use-case orchestration. SQLite is an adapter and additionally repeats critical invariants as defense in depth.

## Ledger lifecycle

```text
Draft ──validate/post──► Posted ──reversal transaction──► Reversed
  │                        │
  └─ may be deleted        └─ economic fields and lines are immutable
```

A reversal creates a new posted entry with debit/credit inverted and links it through `reversal_of_entry_id`. The original is retained and transitions to `reversed` in the same database transaction.

## Accounting periods

- `open`: ordinary, adjustment, opening, closing and reversal entries may be posted.
- `adjustment_only`: only adjustment and reversal entries may be posted.
- `closed`: posting is blocked.
- A closed period cannot transition directly back to ordinary `open`; it may enter the controlled `adjustment_only` state.
- Periods for an organization may not overlap.

## Journal invariants

Before posting:

1. At least two lines.
2. Every line has exactly one positive side: debit or credit.
3. Every line uses the entry base currency.
4. Every account exists in the organization, is active and is postable.
5. Entry date belongs to the assigned accounting period.
6. The period allows the entry kind.
7. Sum(debit) is positive and equals Sum(credit).
8. Monetary accumulation uses checked integer arithmetic.

The SQL migration also enforces posting balance, period state, account availability and immutability so bypassing the UI cannot silently corrupt the ledger.

## Reporting

- Journal: only `posted` and `reversed` entries; draft entries never appear in the official journal.
- General ledger: opening balance before the requested range, ordered movements, running balance and closing balance.
- Trial balance: debit, credit and normal-balance-aware balance per account. Total debit must equal total credit.

Reports read the same `journal_entries` / `journal_entry_lines`; they do not store duplicate financial balances.
