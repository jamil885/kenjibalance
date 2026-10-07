# Operations schema — migration 0003

Migration `0003_operations.sql` adds workflow data that references, but never replaces, the ledger.

## Parties

- `customers`
- `suppliers`

They are organization-scoped and provide the minimum identity fields required by receivables/payables.

## Immediate operations

`operations` represents immediate income, cost and expense workflows. Each row has exactly one corresponding posted journal entry. Money is stored in integer minor units and retains transaction currency, exchange-rate micros and base-currency amounts for later multi-currency expansion.

## Assets

- `assets`
- `asset_depreciations`

An asset records acquisition cost, residual value, useful life, asset/accumulated-depreciation accounts and its acquisition journal. Depreciation rows reference their own posted journals. Database constraints prevent dates before acquisition and depreciation beyond depreciable basis.

## Liabilities and equity

- `liabilities`
- `equity_movements`

Rows retain the accounts involved and the posted journal used to recognize the event.

## Receivables

- `receivables`
- `receivable_payments`
- `receivables_summary` view

The summary view calculates paid, outstanding and derived status. Payment triggers prevent cumulative payment above the document total.

## Payables

- `payables`
- `payable_payments`
- `payables_summary` view

The payable source is explicitly classified as cost, expense or asset. Payment triggers prevent overpayment.

## Integrity policy

Critical rules are repeated in SQLite, even though the Rust application validates them first:

- business records must reference posted journal entries;
- account types must match the semantic role of the operation;
- tax amount/account presence must agree;
- operational rows tied to posted accounting are immutable;
- asset depreciation may not exceed depreciable basis;
- open-item payments may not exceed the outstanding balance.

This is defense in depth. The Accounting Engine remains the primary business-rule layer.
