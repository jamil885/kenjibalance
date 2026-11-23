-- Phase 10: retain the actor responsible for reversing a confirmed import.
ALTER TABLE accounting_import_batches ADD COLUMN reverted_by TEXT
    REFERENCES users(id) ON DELETE RESTRICT;
