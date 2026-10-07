-- Ledgeria Phase 2: Accounting Engine.
-- The ledger is the financial source of truth. Posted entries are immutable;
-- corrections are represented by reversal or adjustment entries.

CREATE TABLE accounting_periods (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    starts_on TEXT NOT NULL CHECK (starts_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND CAST(substr(starts_on, 1, 4) AS INTEGER) BETWEEN 1 AND 9999 AND CAST(substr(starts_on, 6, 2) AS INTEGER) BETWEEN 1 AND 12 AND CAST(substr(starts_on, 9, 2) AS INTEGER) BETWEEN 1 AND (CASE WHEN CAST(substr(starts_on, 6, 2) AS INTEGER) = 2 THEN CASE WHEN ((CAST(substr(starts_on, 1, 4) AS INTEGER) % 4 = 0 AND CAST(substr(starts_on, 1, 4) AS INTEGER) % 100 <> 0) OR CAST(substr(starts_on, 1, 4) AS INTEGER) % 400 = 0) THEN 29 ELSE 28 END WHEN CAST(substr(starts_on, 6, 2) AS INTEGER) IN (4, 6, 9, 11) THEN 30 ELSE 31 END)),
    ends_on TEXT NOT NULL CHECK (ends_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND CAST(substr(ends_on, 1, 4) AS INTEGER) BETWEEN 1 AND 9999 AND CAST(substr(ends_on, 6, 2) AS INTEGER) BETWEEN 1 AND 12 AND CAST(substr(ends_on, 9, 2) AS INTEGER) BETWEEN 1 AND (CASE WHEN CAST(substr(ends_on, 6, 2) AS INTEGER) = 2 THEN CASE WHEN ((CAST(substr(ends_on, 1, 4) AS INTEGER) % 4 = 0 AND CAST(substr(ends_on, 1, 4) AS INTEGER) % 100 <> 0) OR CAST(substr(ends_on, 1, 4) AS INTEGER) % 400 = 0) THEN 29 ELSE 28 END WHEN CAST(substr(ends_on, 6, 2) AS INTEGER) IN (4, 6, 9, 11) THEN 30 ELSE 31 END)),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'adjustment_only', 'closed')),
    closed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (starts_on <= ends_on),
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX accounting_periods_org_name_unique
    ON accounting_periods(organization_id, name);
CREATE INDEX accounting_periods_org_dates_idx
    ON accounting_periods(organization_id, starts_on, ends_on);

CREATE TRIGGER accounting_periods_no_overlap_insert
BEFORE INSERT ON accounting_periods
FOR EACH ROW
WHEN EXISTS (
    SELECT 1 FROM accounting_periods p
     WHERE p.organization_id = NEW.organization_id
       AND NEW.starts_on <= p.ends_on
       AND p.starts_on <= NEW.ends_on
)
BEGIN
    SELECT RAISE(ABORT, 'accounting_period_overlap');
END;

CREATE TRIGGER accounting_periods_no_overlap_update
BEFORE UPDATE OF starts_on, ends_on, organization_id ON accounting_periods
FOR EACH ROW
WHEN EXISTS (
    SELECT 1 FROM accounting_periods p
     WHERE p.organization_id = NEW.organization_id
       AND p.id <> OLD.id
       AND NEW.starts_on <= p.ends_on
       AND p.starts_on <= NEW.ends_on
)
BEGIN
    SELECT RAISE(ABORT, 'accounting_period_overlap');
END;

CREATE TRIGGER accounting_periods_status_transition
BEFORE UPDATE OF status ON accounting_periods
FOR EACH ROW
WHEN NOT (
    NEW.status = OLD.status
    OR (OLD.status = 'open' AND NEW.status IN ('adjustment_only', 'closed'))
    OR (OLD.status = 'closed' AND NEW.status = 'adjustment_only')
    OR (OLD.status = 'adjustment_only' AND NEW.status = 'closed')
)
BEGIN
    SELECT RAISE(ABORT, 'invalid_accounting_period_status_transition');
END;

CREATE TABLE accounts (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    code TEXT NOT NULL CHECK (length(trim(code)) BETWEEN 1 AND 32),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    parent_account_id TEXT,
    account_type TEXT NOT NULL CHECK (account_type IN ('asset', 'liability', 'equity', 'income', 'cost', 'expense')),
    normal_balance TEXT NOT NULL CHECK (normal_balance IN ('debit', 'credit')),
    is_postable INTEGER NOT NULL DEFAULT 1 CHECK (is_postable IN (0, 1)),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, code),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, parent_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT
);

CREATE INDEX accounts_org_parent_idx ON accounts(organization_id, parent_account_id);
CREATE INDEX accounts_org_type_idx ON accounts(organization_id, account_type);

CREATE TRIGGER accounts_parent_not_self
BEFORE INSERT ON accounts
FOR EACH ROW
WHEN NEW.parent_account_id = NEW.id
BEGIN
    SELECT RAISE(ABORT, 'account_cannot_parent_itself');
END;

CREATE TRIGGER accounts_parent_not_self_update
BEFORE UPDATE OF parent_account_id ON accounts
FOR EACH ROW
WHEN NEW.parent_account_id = NEW.id
BEGIN
    SELECT RAISE(ABORT, 'account_cannot_parent_itself');
END;

CREATE TRIGGER accounts_parent_type_insert
BEFORE INSERT ON accounts
FOR EACH ROW
WHEN NEW.parent_account_id IS NOT NULL AND EXISTS (
    SELECT 1 FROM accounts p
     WHERE p.organization_id = NEW.organization_id
       AND p.id = NEW.parent_account_id
       AND p.account_type <> NEW.account_type
)
BEGIN
    SELECT RAISE(ABORT, 'parent_account_type_mismatch');
END;

CREATE TRIGGER accounts_parent_type_update
BEFORE UPDATE OF parent_account_id, account_type ON accounts
FOR EACH ROW
WHEN NEW.parent_account_id IS NOT NULL AND EXISTS (
    SELECT 1 FROM accounts p
     WHERE p.organization_id = NEW.organization_id
       AND p.id = NEW.parent_account_id
       AND p.account_type <> NEW.account_type
)
BEGIN
    SELECT RAISE(ABORT, 'parent_account_type_mismatch');
END;

CREATE TRIGGER accounts_children_type_guard
BEFORE UPDATE OF account_type ON accounts
FOR EACH ROW
WHEN NEW.account_type <> OLD.account_type AND EXISTS (
    SELECT 1 FROM accounts child
     WHERE child.organization_id = OLD.organization_id
       AND child.parent_account_id = OLD.id
       AND child.account_type <> NEW.account_type
)
BEGIN
    SELECT RAISE(ABORT, 'account_type_conflicts_with_children');
END;

CREATE TRIGGER accounts_history_classification_immutable
BEFORE UPDATE OF account_type, normal_balance ON accounts
FOR EACH ROW
WHEN (NEW.account_type <> OLD.account_type OR NEW.normal_balance <> OLD.normal_balance)
 AND EXISTS (
    SELECT 1 FROM journal_entry_lines l
     WHERE l.organization_id = OLD.organization_id AND l.account_id = OLD.id
 )
BEGIN
    SELECT RAISE(ABORT, 'historical_account_classification_is_immutable');
END;

CREATE TABLE journal_sequences (
    organization_id TEXT PRIMARY KEY NOT NULL,
    next_number INTEGER NOT NULL DEFAULT 1 CHECK (next_number > 0),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT
);

CREATE TABLE journal_entries (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    accounting_period_id TEXT NOT NULL,
    entry_number INTEGER,
    entry_date TEXT NOT NULL CHECK (entry_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND CAST(substr(entry_date, 1, 4) AS INTEGER) BETWEEN 1 AND 9999 AND CAST(substr(entry_date, 6, 2) AS INTEGER) BETWEEN 1 AND 12 AND CAST(substr(entry_date, 9, 2) AS INTEGER) BETWEEN 1 AND (CASE WHEN CAST(substr(entry_date, 6, 2) AS INTEGER) = 2 THEN CASE WHEN ((CAST(substr(entry_date, 1, 4) AS INTEGER) % 4 = 0 AND CAST(substr(entry_date, 1, 4) AS INTEGER) % 100 <> 0) OR CAST(substr(entry_date, 1, 4) AS INTEGER) % 400 = 0) THEN 29 ELSE 28 END WHEN CAST(substr(entry_date, 6, 2) AS INTEGER) IN (4, 6, 9, 11) THEN 30 ELSE 31 END)),
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    entry_kind TEXT NOT NULL DEFAULT 'ordinary' CHECK (entry_kind IN ('ordinary', 'adjustment', 'reversal', 'opening', 'closing')),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'posted', 'reversed')),
    base_currency TEXT NOT NULL CHECK (length(base_currency) = 3),
    reversal_of_entry_id TEXT,
    created_by TEXT NOT NULL,
    posted_at TEXT,
    reversed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (
        (status = 'draft' AND entry_number IS NULL AND posted_at IS NULL)
        OR
        (status IN ('posted', 'reversed') AND entry_number IS NOT NULL AND posted_at IS NOT NULL)
    ),
    CHECK (
        (entry_kind = 'reversal' AND reversal_of_entry_id IS NOT NULL)
        OR
        (entry_kind <> 'reversal' AND reversal_of_entry_id IS NULL)
    ),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, entry_number),
    UNIQUE (reversal_of_entry_id),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, accounting_period_id) REFERENCES accounting_periods(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, reversal_of_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);

CREATE INDEX journal_entries_org_date_idx ON journal_entries(organization_id, entry_date, entry_number);
CREATE INDEX journal_entries_period_idx ON journal_entries(organization_id, accounting_period_id);
CREATE INDEX journal_entries_reversal_idx ON journal_entries(reversal_of_entry_id);

CREATE TABLE journal_entry_lines (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    journal_entry_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    sequence INTEGER NOT NULL CHECK (sequence > 0),
    description TEXT,
    debit_minor INTEGER NOT NULL DEFAULT 0 CHECK (debit_minor >= 0),
    credit_minor INTEGER NOT NULL DEFAULT 0 CHECK (credit_minor >= 0),
    currency_code TEXT NOT NULL CHECK (length(currency_code) = 3),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK ((debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)),
    UNIQUE (organization_id, id),
    UNIQUE (journal_entry_id, sequence),
    FOREIGN KEY (organization_id, journal_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE CASCADE,
    FOREIGN KEY (organization_id, account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT
);

CREATE INDEX journal_entry_lines_entry_idx ON journal_entry_lines(journal_entry_id, sequence);
CREATE INDEX journal_entry_lines_account_idx ON journal_entry_lines(organization_id, account_id);

CREATE TRIGGER journal_entries_insert_draft_only
BEFORE INSERT ON journal_entries
FOR EACH ROW
WHEN NEW.status <> 'draft'
BEGIN
    SELECT RAISE(ABORT, 'journal_entry_must_start_as_draft');
END;

-- Lines may be modified only while their parent entry is a draft.
CREATE TRIGGER journal_entry_lines_insert_draft_only
BEFORE INSERT ON journal_entry_lines
FOR EACH ROW
WHEN (SELECT status FROM journal_entries WHERE id = NEW.journal_entry_id) <> 'draft'
BEGIN
    SELECT RAISE(ABORT, 'posted_entry_lines_are_immutable');
END;

CREATE TRIGGER journal_entry_lines_update_draft_only
BEFORE UPDATE ON journal_entry_lines
FOR EACH ROW
WHEN (SELECT status FROM journal_entries WHERE id = OLD.journal_entry_id) <> 'draft'
BEGIN
    SELECT RAISE(ABORT, 'posted_entry_lines_are_immutable');
END;

CREATE TRIGGER journal_entry_lines_delete_draft_only
BEFORE DELETE ON journal_entry_lines
FOR EACH ROW
WHEN (SELECT status FROM journal_entries WHERE id = OLD.journal_entry_id) <> 'draft'
BEGIN
    SELECT RAISE(ABORT, 'posted_entry_lines_are_immutable');
END;

-- Defense in depth: even direct SQL cannot post an unbalanced or invalid entry.
CREATE TRIGGER journal_entries_validate_posting
BEFORE UPDATE OF status ON journal_entries
FOR EACH ROW
WHEN OLD.status = 'draft' AND NEW.status = 'posted'
BEGIN
    SELECT CASE WHEN NEW.entry_number IS NULL OR NEW.posted_at IS NULL
        THEN RAISE(ABORT, 'posting_requires_number_and_timestamp') END;

    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM accounting_periods p
         WHERE p.id = NEW.accounting_period_id
           AND p.organization_id = NEW.organization_id
           AND p.starts_on <= NEW.entry_date
           AND NEW.entry_date <= p.ends_on
           AND (
                p.status = 'open'
                OR (p.status = 'adjustment_only' AND NEW.entry_kind IN ('adjustment', 'reversal'))
           )
    ) THEN RAISE(ABORT, 'period_does_not_allow_posting') END;

    SELECT CASE WHEN (SELECT COUNT(*) FROM journal_entry_lines l WHERE l.journal_entry_id = NEW.id) < 2
        THEN RAISE(ABORT, 'journal_requires_two_lines') END;

    SELECT CASE WHEN (
        SELECT COALESCE(SUM(l.debit_minor), 0) FROM journal_entry_lines l WHERE l.journal_entry_id = NEW.id
    ) <= 0 THEN RAISE(ABORT, 'journal_total_must_be_positive') END;

    SELECT CASE WHEN (
        SELECT COALESCE(SUM(l.debit_minor), 0) FROM journal_entry_lines l WHERE l.journal_entry_id = NEW.id
    ) <> (
        SELECT COALESCE(SUM(l.credit_minor), 0) FROM journal_entry_lines l WHERE l.journal_entry_id = NEW.id
    ) THEN RAISE(ABORT, 'journal_not_balanced') END;

    SELECT CASE WHEN EXISTS (
        SELECT 1
          FROM journal_entry_lines l
          JOIN accounts a ON a.id = l.account_id AND a.organization_id = l.organization_id
         WHERE l.journal_entry_id = NEW.id
           AND (a.is_active = 0 OR a.is_postable = 0)
    ) THEN RAISE(ABORT, 'journal_uses_unavailable_account') END;

    SELECT CASE WHEN EXISTS (
        SELECT 1 FROM journal_entry_lines l
         WHERE l.journal_entry_id = NEW.id
           AND l.currency_code <> NEW.base_currency
    ) THEN RAISE(ABORT, 'journal_currency_mismatch') END;
END;

-- A posted entry can only transition once to reversed. Its economic fields stay immutable.
CREATE TRIGGER journal_entries_posted_immutable
BEFORE UPDATE ON journal_entries
FOR EACH ROW
WHEN OLD.status = 'posted' AND NOT (
    NEW.status = 'reversed'
    AND NEW.reversed_at IS NOT NULL
    AND NEW.id = OLD.id
    AND NEW.organization_id = OLD.organization_id
    AND NEW.accounting_period_id = OLD.accounting_period_id
    AND NEW.entry_number = OLD.entry_number
    AND NEW.entry_date = OLD.entry_date
    AND NEW.description = OLD.description
    AND NEW.entry_kind = OLD.entry_kind
    AND NEW.base_currency = OLD.base_currency
    AND NEW.reversal_of_entry_id IS OLD.reversal_of_entry_id
    AND NEW.created_by = OLD.created_by
    AND NEW.posted_at = OLD.posted_at
)
BEGIN
    SELECT RAISE(ABORT, 'posted_entry_is_immutable');
END;

CREATE TRIGGER journal_entries_reversed_immutable
BEFORE UPDATE ON journal_entries
FOR EACH ROW
WHEN OLD.status = 'reversed'
BEGIN
    SELECT RAISE(ABORT, 'reversed_entry_is_immutable');
END;

CREATE TRIGGER journal_entries_delete_posted_prohibited
BEFORE DELETE ON journal_entries
FOR EACH ROW
WHEN OLD.status <> 'draft'
BEGIN
    SELECT RAISE(ABORT, 'posted_entry_cannot_be_deleted');
END;

CREATE TRIGGER accounting_periods_touch_updated_at
AFTER UPDATE ON accounting_periods
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE accounting_periods
       SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE id = NEW.id;
END;

CREATE TRIGGER accounts_touch_updated_at
AFTER UPDATE ON accounts
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE accounts
       SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE id = NEW.id;
END;

CREATE TRIGGER journal_entries_touch_updated_at
AFTER UPDATE ON journal_entries
FOR EACH ROW
WHEN NEW.status = 'draft' AND NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE journal_entries
       SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE id = NEW.id;
END;
