-- Phase 8: controlled accounting imports.
-- Original source files are represented by a SHA-256 digest; rows remain staged
-- until an explicit confirmation. Posted ledger entries are never mutated here.
CREATE TABLE accounting_import_batches (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('general_journal','general_ledger','trial_balance','chart_of_accounts')),
    original_name TEXT NOT NULL,
    source_sha256 TEXT NOT NULL CHECK (length(source_sha256) = 64),
    source_format TEXT NOT NULL CHECK (source_format IN ('csv','xlsx','xls','xlsb','ods')),
    sheet_name TEXT,
    mapping_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'staged' CHECK (status IN ('staged','validated','confirmed','reverted','aborted')),
    total_rows INTEGER NOT NULL DEFAULT 0 CHECK (total_rows >= 0),
    valid_rows INTEGER NOT NULL DEFAULT 0 CHECK (valid_rows >= 0),
    invalid_rows INTEGER NOT NULL DEFAULT 0 CHECK (invalid_rows >= 0),
    duplicate_rows INTEGER NOT NULL DEFAULT 0 CHECK (duplicate_rows >= 0),
    created_by TEXT NOT NULL,
    confirmed_at TEXT,
    reverted_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, source_type, source_sha256),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX accounting_import_batches_org_created_idx
    ON accounting_import_batches(organization_id, created_at DESC);

CREATE TABLE accounting_import_rows (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    source_row_number INTEGER NOT NULL CHECK (source_row_number > 0),
    raw_json TEXT NOT NULL,
    normalized_json TEXT NOT NULL,
    fingerprint TEXT,
    validation_status TEXT NOT NULL CHECK (validation_status IN ('valid','invalid','possible_duplicate')),
    validation_message TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (batch_id, source_row_number),
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id, batch_id)
        REFERENCES accounting_import_batches(organization_id, id) ON DELETE CASCADE
);
CREATE INDEX accounting_import_rows_batch_status_idx
    ON accounting_import_rows(organization_id, batch_id, validation_status, source_row_number);

CREATE TABLE accounting_import_artifacts (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    artifact_kind TEXT NOT NULL CHECK (artifact_kind IN ('account','journal_entry')),
    artifact_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (batch_id, artifact_kind, artifact_id),
    FOREIGN KEY (organization_id, batch_id)
        REFERENCES accounting_import_batches(organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX accounting_import_artifacts_batch_idx
    ON accounting_import_artifacts(organization_id, batch_id, artifact_kind);

CREATE TRIGGER accounting_import_batch_status_transition
BEFORE UPDATE OF status ON accounting_import_batches
FOR EACH ROW
WHEN NOT (
    NEW.status = OLD.status
    OR (OLD.status = 'staged' AND NEW.status IN ('validated','aborted'))
    OR (OLD.status = 'validated' AND NEW.status IN ('confirmed','aborted'))
    OR (OLD.status = 'confirmed' AND NEW.status = 'reverted')
)
BEGIN
    SELECT RAISE(ABORT, 'invalid_accounting_import_status_transition');
END;

CREATE TRIGGER accounting_import_rows_immutable_after_confirmation
BEFORE UPDATE ON accounting_import_rows
FOR EACH ROW
WHEN (SELECT status FROM accounting_import_batches WHERE id = OLD.batch_id) IN ('confirmed','reverted')
BEGIN
    SELECT RAISE(ABORT, 'confirmed_accounting_import_rows_are_immutable');
END;
CREATE TRIGGER accounting_import_rows_delete_guard
BEFORE DELETE ON accounting_import_rows
FOR EACH ROW
WHEN (SELECT status FROM accounting_import_batches WHERE id = OLD.batch_id) = 'confirmed'
BEGIN
    SELECT RAISE(ABORT, 'confirmed_accounting_import_rows_are_immutable');
END;
