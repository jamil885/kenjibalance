# Banking schema

## Tables

- `bank_accounts`: financial account metadata and 1:1 link to a postable asset/liability ledger account.
- `bank_import_batches`: one mandatory preview/confirmation workflow per statement file.
- `bank_import_rows`: staged normalized rows, validation result and duplicate candidate.
- `bank_transactions`: confirmed external movements; imported rows retain batch/row lineage.
- `bank_transaction_matches`: one-to-one match between external activity and a posted ledger line.
- `reconciliations`: period-level statement vs ledger comparison.
- `reconciliation_items`: immutable snapshot of matched movements when a reconciliation completes.

## Defensive constraints

SQLite independently enforces compatible ledger-account types, staged preview before import, same financial account/amount/direction for matches, current match before reconciliation, and immutability after reconciliation completion.

A duplicate fingerprint is indexed but intentionally not unique. Duplicate detection is a review aid because same-day same-amount transactions can be legitimate.
