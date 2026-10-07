# ADR 0005 — Posted ledger entries are immutable

Status: Accepted

## Decision

A journal entry starts as `draft`. Posting assigns its permanent sequence number and makes economic fields and lines immutable. Corrections use a new reversal or adjustment entry; confirmed entries are not physically deleted.

## Consequences

- Historical financial reports remain reproducible.
- A reversal preserves the original and the correcting entry.
- Drafts may be discarded before posting.
- SQLite triggers repeat the rule so accidental direct SQL cannot mutate a posted ledger line.
