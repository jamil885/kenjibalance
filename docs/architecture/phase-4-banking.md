# Phase 4 — Banking

## Scope

Phase 4 introduces financial accounts, external bank activity, CSV/XLSX-family statement import, duplicate review, ledger matching and reconciliation history. It does not implement Phase 5 financial statements/exports or Phase 6 fiscal rules.

## Boundary

```text
Desktop UI
   │
   ├── Banking Application ── Banking Domain
   │         │
   │         └── SQLite Banking Repository
   │
   └── Importing Application ── Importing Domain
             │
             ├── csv adapter
             └── calamine spreadsheet adapter
```

The Import Engine does not depend on the Accounting Engine. Banking uses the ledger only to validate a financial account link, calculate its accounting balance and match a bank movement against an existing posted journal line.

## Import workflow

```text
File picker
  ↓
format detection / parser
  ↓
headers + suggested mapping
  ↓
user mapping
  ↓
normalization + validation
  ↓
duplicate lookup
  ↓
STAGED PREVIEW
  ↓ explicit selected-row confirmation
bank_transactions
```

No path exists from parser to `journal_entries`.

## Normalized direction

`inflow` and `outflow` are from the user's financial-account perspective. For asset accounts an inflow matches a debit and an outflow matches a credit. For a credit-card liability, a charge/outflow matches a credit and a payment/inflow matches a debit.

## Reconciliation

A reconciliation stores a period, bank statement ending balance, ledger ending balance and their difference. Completion requires zero difference and no unreconciled/unmatched bank activity in the selected period. Completion snapshots the current bank-to-ledger matches in `reconciliation_items`; completed reconciliations and their matches are immutable.
