# ADR 0010 — Bank transactions are external facts, not ledger entries

## Status
Accepted — Phase 4.

## Decision
`bank_transactions` represents activity reported by a bank, card issuer or cash account. Importing or manually recording a bank transaction does **not** create, modify or post a `JournalEntry`.

A bank transaction may be matched to exactly one posted `journal_entry_line` for the financial account linked to `bank_accounts.ledger_account_id`. The match must agree on amount and ledger side. Reconciliation records the accepted match without duplicating accounting balances.

## Consequences
- Statement import cannot silently mutate the Accounting Engine.
- Missing accounting entries remain visible as unmatched bank activity and must be classified through a later explicit accounting workflow.
- Reversed/adjusted accounting history remains traceable rather than being overwritten by bank data.
