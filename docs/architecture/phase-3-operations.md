# Phase 3 — Operations

## Scope

Phase 3 adds the business workflows that sit on top of the Phase 2 Accounting Engine:

- immediate income;
- direct costs;
- expenses;
- fixed assets and straight-line depreciation;
- liabilities;
- equity movements;
- accounts receivable and collections;
- accounts payable and payments;
- customers and suppliers needed by those workflows.

It deliberately does **not** implement Banking imports/reconciliation (Phase 4), financial-statement exports (Phase 5) or Panama tax calculation rules (Phase 6).

## Dependency direction

```text
React Operations UI
        │
        ▼
    Tauri commands
        │
        ▼
ledgeria-operations-application
        │
        ├──────────────► ledgeria-accounting-domain
        │                 validates every generated journal
        ▼
ledgeria-operations-domain
        │
        ▼ repository port
ledgeria-persistence-sqlite
        │
        ├── journal_entries / journal_entry_lines
        └── operational tables
```

The Operations domain never becomes a second ledger. Business records point to posted journal entries; official balances and reports continue to read Phase 2 ledger tables.

## Accounting mappings

### Immediate income

```text
Dr  settlement asset             total
Cr  income                       net
Cr  tax liability                explicit tax, when provided
```

### Cost or expense

```text
Dr  cost/expense                 net
Dr  tax asset                    explicit tax, when provided
Cr  settlement asset/liability   total
```

### Fixed asset purchase

```text
Dr  fixed asset                  acquisition cost
Cr  settlement account           acquisition cost
```

### Depreciation

```text
Dr  depreciation expense
Cr  accumulated depreciation
```

Phase 3 implements the straight-line calculation contract and prevents cumulative depreciation from exceeding depreciable basis. The final scheduled depreciation absorbs integer-minor-unit rounding.

### Liability inception

```text
Dr  settlement/asset account
Cr  liability account
```

### Equity

Contributions/capital credit equity and debit the counterpart asset. Withdrawals debit equity and credit the counterpart asset. Profit allocation moves value between equity/result accounts according to the selected counterpart.

### Receivable

```text
Dr  accounts receivable          total
Cr  income                       net
Cr  tax liability                explicit tax, when provided
```

Collection:

```text
Dr  settlement asset
Cr  accounts receivable
```

### Payable

```text
Dr  cost/expense/asset           net
Dr  tax asset                    explicit tax, when provided
Cr  accounts payable             total
```

Payment:

```text
Dr  accounts payable
Cr  settlement asset
```

## Tax boundary

Phase 3 accepts an **explicit** tax amount and an explicit tax account. It does not decide whether ITBMS applies, which rate applies, whether a purchase is creditable, or any other Panama fiscal rule. Those decisions belong to the versioned Fiscal Engine planned for Phase 6.

This prevents provisional tax assumptions from becoming hidden accounting rules.

## Open items

Receivable/payable amounts, payments and outstanding balances are derived through SQL views. Overpayment is blocked at the database boundary. Status is derived using the policy in ADR 0009 rather than stored as an independently mutable field.

## Atomicity

A generated journal and its business record commit in one SQLite transaction (ADR 0008). SQL additionally verifies that business records reference posted journal entries and account classifications compatible with the operation type.

## User interface

Phase 3 replaces placeholders with real workspaces for:

- Operations: income, cost, expense, liability and equity movement entry;
- Accounts receivable: customer/document creation, open-item list and collection;
- Accounts payable: supplier/document creation, open-item list and payment;
- Assets: acquisition register and depreciation posting.

The remaining later-phase navigation destinations stay placeholders.
