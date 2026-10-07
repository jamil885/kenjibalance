# Bank statement import rules

## Supported in Phase 4

- CSV, including comma/semicolon/tab delimiter detection.
- XLSX/XLSM, XLS, XLSB and ODS through the spreadsheet adapter.
- Manual column mapping.
- Suggested mappings for common Spanish/English headers.
- Date normalization for ISO and common `DD/MM/YYYY` forms.
- Dot or comma decimal conventions without binary floating-point money parsing.
- Optional statement balance and reference fields.

## Required mappings

A valid row needs date, description and an amount/direction. The amount can be represented by either:

- one signed `amount` column; or
- separate `debit` and `credit` columns.

## Duplicate fingerprint

The current exact heuristic uses normalized date, description, direction, amount and optional reference. A matching fingerprint is shown as a **possible duplicate** and is unselected by default. It is never silently discarded.

## Explicit non-goals

PDF parsing is not enabled in Phase 4. The adapter boundary is intentionally extensible so bank-specific PDF parsers can be added later after deterministic fixtures and extraction rules exist.
