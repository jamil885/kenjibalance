# Accounting schema — migration 0002

## Tables

### `accounts`

Hierarchical chart of accounts scoped to an organization. Codes are unique per organization. Parent references use a composite foreign key so an account cannot point to another organization's account.

Important fields: `account_type`, `normal_balance`, `is_postable`, `is_active`. Parent and child accounts must share the same `account_type`, preventing semantically invalid hierarchies such as an expense account below Assets. Once an account has journal history, its `account_type` and `normal_balance` are immutable so historical reports cannot be reinterpreted silently; code, name and active state remain manageable through controlled application use-cases.

### `accounting_periods`

Non-overlapping organization periods with states `open`, `adjustment_only` and `closed`. Once a period leaves `open`, it cannot return to ordinary posting. A closed period may enter `adjustment_only` for controlled adjustment/reversal posting and can then return only to `closed`.

### `journal_entries`

Journal header. `entry_number` is assigned only during posting. Posted entries are immutable and are never physically deleted. Reversals retain `reversal_of_entry_id`.

### `journal_entry_lines`

Exact integer minor-unit debit/credit lines. Each line contains exactly one positive side. Lines may change only while the parent entry is a draft.

### `journal_sequences`

Per-organization atomic sequence for journal numbers. Posting uses an immediate SQLite transaction to allocate a number without duplicates.

## Money representation

The accounting persistence layer stores monetary amounts as signed 64-bit integer minor units. For USD/Balboa, `B/. 500.25` is `50025`. SQLite `REAL` is not used for ledger amounts.

The current Phase 2 journal is base-currency-only at posting time. The data architecture reserves multi-currency expansion for the operation/import phases rather than introducing partially correct FX accounting early.
