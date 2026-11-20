# Intelligent Accounting Import — Technical Design

Branch: `feature/intelligent-accounting-import`

## Goal

Add a controlled migration workflow for accounting source files. Imports must be staged, validated, reviewed, and explicitly committed. Existing banking imports remain independent and unchanged.

## Repository findings

- Desktop frontend: React + TypeScript; Tauri 2 commands in `apps/desktop/src-tauri/src/lib.rs`.
- Accounting domain/application: `crates/accounting-domain` and `crates/accounting-application`.
- SQLite persistence and sequential migrations: `crates/persistence-sqlite`, migrations 0001–0007.
- Existing file reader: `crates/importing-application`, using `calamine` for spreadsheets and `csv` for CSV.
- Existing bank import pipeline already inspects headers, normalizes rows, fingerprints transactions, stages batches, and requires explicit confirmation.
- Existing accounting posting rules enforce valid periods, active/postable accounts, currency consistency, minimum two lines, and balanced debit/credit totals. Posted journal entries are immutable.
- Documents are stored separately by the reliability/document service and deduplicated by SHA-256.

## Import types and their semantics

1. **Chart of accounts** — map external code, name, parent code, account type, normal balance, and postability. Resolve parents before children. Never silently overwrite existing accounts; require explicit mapping or skip/create decisions.
2. **General journal** — group rows by source entry identifier; each group becomes one balanced journal entry. Preserve source entry number/reference in import metadata, not as KenjiBalance's generated sequence number.
3. **General ledger** — treat as account-level movements. Reconstruct journal entries only if the source contains enough counter-account or transaction-group information to prove double-entry. Otherwise import as reconciliation evidence or opening balances only after explicit user choice; never fabricate counterpart accounts.
4. **Trial balance** — import account-level debit/credit balances as opening balances or validation data. A trial balance alone cannot recreate historical journal detail.
5. **Financial statements** — parse as verification/reference data, not journal transactions.
6. **Receivables/payables/assets** — separate later adapters because they must populate operational subledgers as well as the general ledger.
7. **Invoices, receipts, vouchers and PDFs** — initially archive as managed documents; OCR/extraction is a later capability and must remain review-first.

## Workflow

1. Inspect file metadata, sheets, headers, and sample rows.
2. Detect likely document type from headers and user confirmation.
3. Map columns and configure date/decimal conventions.
4. Normalize rows while retaining source row numbers and raw row data.
5. Validate required fields, account mappings, dates, currencies, grouping, duplicate fingerprints, and debit/credit equality.
6. Show a preview with valid, warning, duplicate, and invalid counts and row-level messages.
7. Commit only selected valid data inside a single SQLite transaction per import batch.
8. Write an audit event and retain source file name, SHA-256, selected sheet, mappings, actor, timestamp, and created record identifiers.
9. Provide a safe cancellation path before commit. Never delete or rewrite posted entries to undo a migration; use explicit reversals for posted accounting records.

## Proposed implementation sequence

### Milestone 1 — reusable accounting file inspection and staging
- Add accounting import document types, mapping DTOs, normalized row DTOs, and a preview contract.
- Reuse spreadsheet/CSV parsing and source hash calculation.
- Add batch metadata and staged row persistence in a new migration (0008).
- Add Tauri commands for inspect, preview, and batch listing/cancellation.
- Add a dedicated Import & Migration page with file selection, sheet selection, mapping, and mandatory preview.
- No accounting balances are changed in this milestone.

### Milestone 2 — chart of accounts
- Add account classification mapping and hierarchy resolution.
- Add transactional create/skip/link behavior and duplicate protection.
- Test parent ordering, duplicate codes, existing chart behavior, and organization isolation.

### Milestone 3 — general journal
- Group rows by source entry key.
- Require every group to balance and reference an existing active/postable account and open/adjustment period.
- Create draft entries in one atomic batch; offer explicit posting only after successful preview.
- Preserve source references and idempotency keys.

### Milestone 4 — trial balance and general ledger
- Support opening balances with an explicit effective date and opening-equity balancing policy chosen by the user.
- Use ledger data to verify existing entries or import reconstructable transaction groups only.
- Reject ambiguous or unbalanced reconstruction.

### Milestone 5 — operational subledgers and document extraction
- Add separate adapters for receivables, payables, assets, and source-document links.
- PDFs and scanned documents remain archived until reviewed extraction is available.

## Non-negotiable safeguards

- Organization-scoped foreign keys and validation on every command.
- No automatic posting during file parsing or preview.
- No implicit account creation or classification guessing at commit time.
- No duplicate batch commit; source hash and normalized content fingerprints provide idempotency.
- No bypass of existing accounting domain validation or SQLite posting triggers.
- Atomic writes for each confirmed batch.
- Clear warnings when the source does not contain enough detail to reconstruct accounting history.
- Tests for malformed rows, mixed decimal separators, invalid dates, duplicate imports, unbalanced journals, closed periods, and transaction rollback.

## Current implementation boundary

This document records the audited design and implementation sequence. The branch is intentionally isolated. No production accounting records or main-branch files have been changed by this design step.
