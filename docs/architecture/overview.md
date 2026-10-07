# Architecture overview

```text
React UI
   │
   ▼
Tauri command boundary
   │
   ├───────────────┐
   ▼               ▼
Accounting       Operations
Application      Application
   │               │
   ▼               ├────────► Accounting Domain
Accounting Domain ▼
                 Operations Domain
   │               │
   └───────┬───────┘
           ▼ repository ports
    SQLite outer adapter
```

## Current dependency rule

`ledgeria-accounting-domain` remains the financial core and has no dependency on React, Tauri, filesystem APIs or SQLite. `ledgeria-accounting-application` exposes accounting use cases against an `AccountingRepository` port.

Phase 3 adds `ledgeria-operations-domain` and `ledgeria-operations-application`. The Operations application layer uses Accounting Domain types and validation to construct every accounting event; it does not create an independent ledger. `ledgeria-persistence-sqlite` implements both repository ports as an outer adapter. Tauri is another outer adapter exposing explicit commands to React.

The frontend cannot import a SQLite plugin and cannot perform arbitrary SQL.

## Source-of-truth rule

The journal ledger is the financial source of truth. Operational records exist for workflow, documents, parties, due dates and traceability, but all financial reports continue to derive from posted journal lines. Operational records link to their accounting entry instead of maintaining an independent financial balance.

## Atomic operation rule

A Phase 3 operation and the posted journal entry it generates commit in the same SQLite transaction. If either side fails, neither side persists. See ADR 0008.

## Current phase boundary

Implemented through **Phase 3 — Operations**:

- Foundation/platform shell;
- Accounting Engine: accounts, periods, journals, reversals, journal/ledger/trial balance;
- Operations: income, cost, expense, assets/depreciation, liabilities, equity, receivables/payables and their payments.

Not yet implemented: Banking/import/reconciliation (Phase 4), broader financial reports/export (Phase 5), Fiscal Panama (Phase 6), later reliability hardening and polish.
