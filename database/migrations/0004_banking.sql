-- Ledgeria Phase 4: Banking
-- Imported bank activity is staged and previewed before confirmation.
-- Bank transactions are external facts and do not create accounting entries automatically.

CREATE TABLE bank_accounts (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    institution_name TEXT,
    account_type TEXT NOT NULL CHECK (account_type IN ('checking', 'savings', 'credit_card', 'cash', 'other')),
    currency_code TEXT NOT NULL CHECK (length(currency_code) = 3),
    ledger_account_id TEXT NOT NULL,
    opening_balance_minor INTEGER NOT NULL DEFAULT 0,
    opening_balance_date TEXT NOT NULL CHECK (date(opening_balance_date) = opening_balance_date),
    masked_identifier TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, ledger_account_id),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, ledger_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX bank_accounts_org_name_idx ON bank_accounts(organization_id, name COLLATE NOCASE);

CREATE TRIGGER bank_account_ledger_type_guard_insert
BEFORE INSERT ON bank_accounts
BEGIN
    SELECT CASE
        WHEN NEW.account_type IN ('checking','savings','cash') AND
             (SELECT account_type FROM accounts WHERE organization_id=NEW.organization_id AND id=NEW.ledger_account_id) <> 'asset'
        THEN RAISE(ABORT, 'bank_account_requires_asset_ledger_account')
        WHEN NEW.account_type = 'credit_card' AND
             (SELECT account_type FROM accounts WHERE organization_id=NEW.organization_id AND id=NEW.ledger_account_id) <> 'liability'
        THEN RAISE(ABORT, 'credit_card_requires_liability_ledger_account')
        WHEN NEW.account_type = 'other' AND
             (SELECT account_type FROM accounts WHERE organization_id=NEW.organization_id AND id=NEW.ledger_account_id) NOT IN ('asset','liability')
        THEN RAISE(ABORT, 'other_financial_account_requires_asset_or_liability')
    END;
END;

CREATE TRIGGER bank_account_ledger_type_guard_update
BEFORE UPDATE OF account_type, ledger_account_id ON bank_accounts
BEGIN
    SELECT CASE
        WHEN NEW.account_type IN ('checking','savings','cash') AND
             (SELECT account_type FROM accounts WHERE organization_id=NEW.organization_id AND id=NEW.ledger_account_id) <> 'asset'
        THEN RAISE(ABORT, 'bank_account_requires_asset_ledger_account')
        WHEN NEW.account_type = 'credit_card' AND
             (SELECT account_type FROM accounts WHERE organization_id=NEW.organization_id AND id=NEW.ledger_account_id) <> 'liability'
        THEN RAISE(ABORT, 'credit_card_requires_liability_ledger_account')
        WHEN NEW.account_type = 'other' AND
             (SELECT account_type FROM accounts WHERE organization_id=NEW.organization_id AND id=NEW.ledger_account_id) NOT IN ('asset','liability')
        THEN RAISE(ABORT, 'other_financial_account_requires_asset_or_liability')
    END;
END;

CREATE TABLE bank_import_batches (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    bank_account_id TEXT NOT NULL,
    source_file_name TEXT NOT NULL CHECK (length(trim(source_file_name)) > 0),
    source_file_hash TEXT NOT NULL CHECK (length(source_file_hash) >= 16),
    source_format TEXT NOT NULL CHECK (source_format IN ('csv', 'xlsx', 'xls', 'xlsb', 'ods')),
    sheet_name TEXT,
    column_mapping_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'previewed' CHECK (status IN ('previewed', 'imported', 'cancelled')),
    total_rows INTEGER NOT NULL DEFAULT 0 CHECK (total_rows >= 0),
    valid_rows INTEGER NOT NULL DEFAULT 0 CHECK (valid_rows >= 0),
    duplicate_rows INTEGER NOT NULL DEFAULT 0 CHECK (duplicate_rows >= 0),
    invalid_rows INTEGER NOT NULL DEFAULT 0 CHECK (invalid_rows >= 0),
    imported_rows INTEGER NOT NULL DEFAULT 0 CHECK (imported_rows >= 0),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    confirmed_at TEXT,
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id, bank_account_id) REFERENCES bank_accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX bank_import_batches_account_idx ON bank_import_batches(organization_id, bank_account_id, created_at DESC);

CREATE TABLE bank_import_rows (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    import_batch_id TEXT NOT NULL,
    source_row_number INTEGER NOT NULL CHECK (source_row_number > 0),
    raw_json TEXT NOT NULL,
    transaction_date TEXT CHECK (transaction_date IS NULL OR date(transaction_date) = transaction_date),
    description TEXT,
    direction TEXT CHECK (direction IS NULL OR direction IN ('inflow', 'outflow')),
    amount_minor INTEGER CHECK (amount_minor IS NULL OR amount_minor > 0),
    balance_minor INTEGER,
    reference TEXT,
    fingerprint TEXT,
    validation_status TEXT NOT NULL CHECK (validation_status IN ('valid', 'invalid', 'possible_duplicate')),
    validation_message TEXT,
    duplicate_of_transaction_id TEXT,
    selected INTEGER NOT NULL DEFAULT 0 CHECK (selected IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, import_batch_id, source_row_number),
    FOREIGN KEY (organization_id, import_batch_id) REFERENCES bank_import_batches(organization_id, id) ON DELETE CASCADE,
    FOREIGN KEY (duplicate_of_transaction_id) REFERENCES bank_transactions(id) ON DELETE SET NULL
);
CREATE INDEX bank_import_rows_batch_idx ON bank_import_rows(organization_id, import_batch_id, source_row_number);

CREATE TABLE bank_transactions (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    bank_account_id TEXT NOT NULL,
    transaction_date TEXT NOT NULL CHECK (date(transaction_date) = transaction_date),
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    direction TEXT NOT NULL CHECK (direction IN ('inflow', 'outflow')),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    balance_minor INTEGER,
    reference TEXT,
    source_kind TEXT NOT NULL CHECK (source_kind IN ('import', 'manual')),
    import_batch_id TEXT,
    import_row_id TEXT,
    fingerprint TEXT,
    raw_json TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, import_row_id),
    FOREIGN KEY (organization_id, bank_account_id) REFERENCES bank_accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, import_batch_id) REFERENCES bank_import_batches(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, import_row_id) REFERENCES bank_import_rows(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT,
    CHECK ((source_kind='import' AND import_batch_id IS NOT NULL AND import_row_id IS NOT NULL) OR
           (source_kind='manual' AND import_batch_id IS NULL AND import_row_id IS NULL))
);
CREATE INDEX bank_transactions_account_date_idx ON bank_transactions(organization_id, bank_account_id, transaction_date, id);
CREATE INDEX bank_transactions_fingerprint_idx ON bank_transactions(organization_id, bank_account_id, fingerprint);

CREATE TABLE bank_transaction_matches (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    bank_transaction_id TEXT NOT NULL,
    journal_entry_line_id TEXT NOT NULL,
    matched_by TEXT NOT NULL,
    matched_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, bank_transaction_id),
    UNIQUE (organization_id, journal_entry_line_id),
    FOREIGN KEY (organization_id, bank_transaction_id) REFERENCES bank_transactions(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, journal_entry_line_id) REFERENCES journal_entry_lines(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (matched_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX bank_matches_transaction_idx ON bank_transaction_matches(organization_id, bank_transaction_id);

CREATE TRIGGER bank_match_ledger_account_guard
BEFORE INSERT ON bank_transaction_matches
BEGIN
    SELECT CASE WHEN (
        SELECT jel.account_id
          FROM journal_entry_lines jel
         WHERE jel.organization_id=NEW.organization_id AND jel.id=NEW.journal_entry_line_id
    ) <> (
        SELECT ba.ledger_account_id
          FROM bank_transactions bt
          JOIN bank_accounts ba ON ba.organization_id=bt.organization_id AND ba.id=bt.bank_account_id
         WHERE bt.organization_id=NEW.organization_id AND bt.id=NEW.bank_transaction_id
    ) THEN RAISE(ABORT, 'bank_match_wrong_ledger_account') END;

    SELECT CASE WHEN (
        SELECT je.status
          FROM journal_entry_lines jel
          JOIN journal_entries je ON je.organization_id=jel.organization_id AND je.id=jel.journal_entry_id
         WHERE jel.organization_id=NEW.organization_id AND jel.id=NEW.journal_entry_line_id
    ) NOT IN ('posted','reversed') THEN RAISE(ABORT, 'bank_match_requires_posted_entry') END;

    SELECT CASE WHEN (
        SELECT CASE ba.account_type
            WHEN 'credit_card' THEN CASE bt.direction WHEN 'outflow' THEN jel.credit_minor ELSE jel.debit_minor END
            ELSE CASE bt.direction WHEN 'inflow' THEN jel.debit_minor ELSE jel.credit_minor END
        END
          FROM bank_transactions bt
          JOIN bank_accounts ba ON ba.organization_id=bt.organization_id AND ba.id=bt.bank_account_id
          JOIN journal_entry_lines jel ON jel.organization_id=NEW.organization_id AND jel.id=NEW.journal_entry_line_id
         WHERE bt.organization_id=NEW.organization_id AND bt.id=NEW.bank_transaction_id
    ) <> (
        SELECT amount_minor FROM bank_transactions WHERE organization_id=NEW.organization_id AND id=NEW.bank_transaction_id
    ) THEN RAISE(ABORT, 'bank_match_amount_or_direction_mismatch') END;
END;

CREATE TABLE reconciliations (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    bank_account_id TEXT NOT NULL,
    starts_on TEXT NOT NULL CHECK (date(starts_on) = starts_on),
    ends_on TEXT NOT NULL CHECK (date(ends_on) = ends_on AND ends_on >= starts_on),
    statement_ending_balance_minor INTEGER NOT NULL,
    ledger_ending_balance_minor INTEGER NOT NULL,
    difference_minor INTEGER NOT NULL CHECK (difference_minor = statement_ending_balance_minor - ledger_ending_balance_minor),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'completed')),
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    completed_at TEXT,
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id, bank_account_id) REFERENCES bank_accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX reconciliations_account_period_idx ON reconciliations(organization_id, bank_account_id, starts_on, ends_on);

CREATE TABLE reconciliation_items (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    reconciliation_id TEXT NOT NULL,
    bank_transaction_id TEXT NOT NULL,
    journal_entry_line_id TEXT NOT NULL,
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    direction TEXT NOT NULL CHECK (direction IN ('inflow', 'outflow')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, reconciliation_id, bank_transaction_id),
    UNIQUE (organization_id, bank_transaction_id),
    FOREIGN KEY (organization_id, reconciliation_id) REFERENCES reconciliations(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, bank_transaction_id) REFERENCES bank_transactions(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, journal_entry_line_id) REFERENCES journal_entry_lines(organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX reconciliation_items_reconciliation_idx ON reconciliation_items(organization_id, reconciliation_id);

CREATE TRIGGER reconciliation_item_requires_current_match
BEFORE INSERT ON reconciliation_items
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM bank_transaction_matches m
         WHERE m.organization_id=NEW.organization_id
           AND m.bank_transaction_id=NEW.bank_transaction_id
           AND m.journal_entry_line_id=NEW.journal_entry_line_id
    ) THEN RAISE(ABORT, 'reconciliation_item_requires_current_match') END;
END;

CREATE TRIGGER completed_reconciliation_is_immutable_update
BEFORE UPDATE ON reconciliations
WHEN OLD.status='completed'
BEGIN
    SELECT RAISE(ABORT, 'completed_reconciliation_is_immutable');
END;

CREATE TRIGGER completed_reconciliation_is_immutable_delete
BEFORE DELETE ON reconciliations
WHEN OLD.status='completed'
BEGIN
    SELECT RAISE(ABORT, 'completed_reconciliation_is_immutable');
END;

CREATE TRIGGER reconciled_match_is_immutable_delete
BEFORE DELETE ON bank_transaction_matches
WHEN EXISTS (
    SELECT 1 FROM reconciliation_items ri
    JOIN reconciliations r ON r.organization_id=ri.organization_id AND r.id=ri.reconciliation_id
    WHERE ri.organization_id=OLD.organization_id
      AND ri.bank_transaction_id=OLD.bank_transaction_id
      AND r.status='completed'
)
BEGIN
    SELECT RAISE(ABORT, 'reconciled_match_is_immutable');
END;

CREATE VIEW bank_transactions_status AS
SELECT
    bt.*,
    CASE WHEN m.id IS NULL THEN 0 ELSE 1 END AS is_matched,
    m.journal_entry_line_id,
    CASE WHEN EXISTS (
        SELECT 1 FROM reconciliation_items ri
        JOIN reconciliations r ON r.organization_id=ri.organization_id AND r.id=ri.reconciliation_id
        WHERE ri.organization_id=bt.organization_id AND ri.bank_transaction_id=bt.id AND r.status='completed'
    ) THEN 1 ELSE 0 END AS is_reconciled
FROM bank_transactions bt
LEFT JOIN bank_transaction_matches m
  ON m.organization_id=bt.organization_id AND m.bank_transaction_id=bt.id;

-- Defense in depth: an imported transaction can only be promoted from a staged preview row.
CREATE TRIGGER bank_transaction_import_requires_preview
BEFORE INSERT ON bank_transactions
WHEN NEW.source_kind='import'
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1
          FROM bank_import_batches b
          JOIN bank_import_rows r
            ON r.organization_id=b.organization_id AND r.import_batch_id=b.id
         WHERE b.organization_id=NEW.organization_id
           AND b.id=NEW.import_batch_id
           AND b.bank_account_id=NEW.bank_account_id
           AND b.status='previewed'
           AND r.id=NEW.import_row_id
           AND r.validation_status IN ('valid','possible_duplicate')
    ) THEN RAISE(ABORT, 'bank_import_requires_previewed_valid_row') END;
END;

CREATE TRIGGER imported_bank_transaction_is_immutable_update
BEFORE UPDATE ON bank_transactions
WHEN OLD.source_kind='import'
BEGIN
    SELECT RAISE(ABORT, 'imported_bank_transaction_is_immutable');
END;

CREATE TRIGGER reconciled_bank_transaction_is_immutable_delete
BEFORE DELETE ON bank_transactions
WHEN EXISTS (
    SELECT 1 FROM reconciliation_items ri
    JOIN reconciliations r ON r.organization_id=ri.organization_id AND r.id=ri.reconciliation_id
    WHERE ri.organization_id=OLD.organization_id AND ri.bank_transaction_id=OLD.id AND r.status='completed'
)
BEGIN
    SELECT RAISE(ABORT, 'reconciled_bank_transaction_is_immutable');
END;

CREATE TRIGGER completed_reconciliation_items_are_immutable_delete
BEFORE DELETE ON reconciliation_items
WHEN EXISTS (
    SELECT 1 FROM reconciliations r
     WHERE r.organization_id=OLD.organization_id AND r.id=OLD.reconciliation_id AND r.status='completed'
)
BEGIN
    SELECT RAISE(ABORT, 'completed_reconciliation_items_are_immutable');
END;
