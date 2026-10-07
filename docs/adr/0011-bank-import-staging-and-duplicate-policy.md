# ADR 0011 — Bank imports require staging, preview and explicit confirmation

## Status
Accepted — Phase 4.

## Decision
CSV/XLSX-family files are parsed by the independent Import Engine. Parsed rows are normalized into a staging batch (`bank_import_batches` + `bank_import_rows`) before any `bank_transactions` row may exist.

The user must review a preview and explicitly confirm selected valid rows. SQLite additionally blocks an imported transaction unless its source row belongs to a batch whose status is `previewed`.

Possible duplicates are heuristics, not hard uniqueness assumptions. Date, amount, description and reference contribute to a stable fingerprint. A possible duplicate is unselected by default but can be explicitly imported because legitimate repeated charges can share those attributes.

## Consequences
- Re-importing a statement cannot bypass the preview workflow.
- False-positive duplicate detection does not destroy legitimate financial activity.
- The original normalized/raw row remains traceable to its import batch.
