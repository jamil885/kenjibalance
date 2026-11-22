-- Phase 9: close audit mutation gaps for confirmed accounting imports.
-- Confirmed and reverted staging rows and artifact links are permanent audit data.
DROP TRIGGER IF EXISTS accounting_import_rows_delete_guard;
CREATE TRIGGER accounting_import_rows_delete_guard
BEFORE DELETE ON accounting_import_rows
FOR EACH ROW
WHEN (SELECT status FROM accounting_import_batches WHERE id = OLD.batch_id) IN ('confirmed','reverted')
BEGIN
    SELECT RAISE(ABORT, 'confirmed_accounting_import_rows_are_immutable');
END;

CREATE TRIGGER IF NOT EXISTS accounting_import_artifacts_update_guard
BEFORE UPDATE ON accounting_import_artifacts
FOR EACH ROW
WHEN (SELECT status FROM accounting_import_batches WHERE id = OLD.batch_id) IN ('confirmed','reverted')
BEGIN
    SELECT RAISE(ABORT, 'confirmed_accounting_import_artifacts_are_immutable');
END;

CREATE TRIGGER IF NOT EXISTS accounting_import_artifacts_delete_guard
BEFORE DELETE ON accounting_import_artifacts
FOR EACH ROW
WHEN (SELECT status FROM accounting_import_batches WHERE id = OLD.batch_id) IN ('confirmed','reverted')
BEGIN
    SELECT RAISE(ABORT, 'confirmed_accounting_import_artifacts_are_immutable');
END;
