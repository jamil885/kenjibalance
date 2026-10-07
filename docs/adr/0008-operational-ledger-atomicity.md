# ADR 0008 — Operational records and ledger postings commit atomically

Status: Accepted

## Context

Phase 3 introduces business-facing records such as income, expenses, assets, liabilities, receivables and payables. These records are useful for workflow and traceability, but the accounting ledger remains the financial source of truth.

A failure after posting a journal entry but before saving the business record would leave an orphan accounting event. The inverse would leave an operational event without accounting.

## Decision

Every Phase 3 operation that has an accounting effect is persisted in the same SQLite transaction as its journal entry.

The application layer builds and validates the `JournalEntry` using the Phase 2 Accounting Engine. The SQLite adapter then:

1. starts an immediate transaction;
2. inserts the journal draft and its lines;
3. allocates the permanent entry number;
4. posts the journal entry;
5. inserts the associated operational record;
6. commits both together.

If any step fails, the entire transaction is rolled back.

The operational record references the posted `journal_entry_id`. SQL triggers reject links to non-posted entries as defense in depth.

## Consequences

- The ledger stays the source of truth for financial reporting.
- Operational modules cannot silently create unaccounted financial events.
- Failed business-record insertion cannot leave a posted orphan journal entry.
- Later modules may navigate from a business record to its accounting entry without duplicating balances.
- Operations repositories must not independently implement accounting rules; they consume the Accounting Engine contract.
