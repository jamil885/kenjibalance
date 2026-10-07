-- Ledgeria Phase 3: Operations
-- Business records are linked 1:1 to posted journal entries. The ledger remains the financial source of truth.

CREATE TABLE customers (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    tax_id TEXT,
    email TEXT,
    phone TEXT,
    notes TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT
);
CREATE INDEX customers_org_name_idx ON customers(organization_id, name COLLATE NOCASE);

CREATE TABLE suppliers (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    tax_id TEXT,
    email TEXT,
    phone TEXT,
    notes TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT
);
CREATE INDEX suppliers_org_name_idx ON suppliers(organization_id, name COLLATE NOCASE);

-- Immediate income/cost/expense operations. Taxes are explicit amounts only; Phase 3 does not calculate tax rules.
CREATE TABLE operations (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    operation_kind TEXT NOT NULL CHECK (operation_kind IN ('income', 'cost', 'expense')),
    operation_date TEXT NOT NULL CHECK (operation_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND date(operation_date) = operation_date),
    counterparty_name TEXT,
    concept TEXT NOT NULL CHECK (length(trim(concept)) > 0),
    currency_code TEXT NOT NULL CHECK (length(currency_code) = 3),
    exchange_rate_micros INTEGER NOT NULL DEFAULT 1000000 CHECK (exchange_rate_micros > 0),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    tax_minor INTEGER NOT NULL DEFAULT 0 CHECK (tax_minor >= 0),
    total_minor INTEGER NOT NULL CHECK (total_minor = amount_minor + tax_minor),
    base_amount_minor INTEGER NOT NULL CHECK (base_amount_minor > 0),
    base_tax_minor INTEGER NOT NULL DEFAULT 0 CHECK (base_tax_minor >= 0),
    base_total_minor INTEGER NOT NULL CHECK (base_total_minor = base_amount_minor + base_tax_minor),
    primary_account_id TEXT NOT NULL,
    settlement_account_id TEXT NOT NULL,
    tax_account_id TEXT,
    journal_entry_id TEXT NOT NULL,
    document_reference TEXT,
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK ((tax_minor = 0 AND tax_account_id IS NULL) OR (tax_minor > 0 AND tax_account_id IS NOT NULL)),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, journal_entry_id),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, primary_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, settlement_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, tax_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, journal_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX operations_org_date_idx ON operations(organization_id, operation_date, operation_kind);

CREATE TABLE assets (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    acquisition_date TEXT NOT NULL CHECK (date(acquisition_date) = acquisition_date),
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    currency_code TEXT NOT NULL CHECK (length(currency_code) = 3),
    exchange_rate_micros INTEGER NOT NULL DEFAULT 1000000 CHECK (exchange_rate_micros > 0),
    cost_minor INTEGER NOT NULL CHECK (cost_minor > 0),
    base_cost_minor INTEGER NOT NULL CHECK (base_cost_minor > 0),
    residual_value_minor INTEGER NOT NULL DEFAULT 0 CHECK (residual_value_minor >= 0 AND residual_value_minor < base_cost_minor),
    useful_life_months INTEGER NOT NULL CHECK (useful_life_months > 0),
    depreciation_method TEXT NOT NULL CHECK (depreciation_method IN ('straight_line')),
    asset_account_id TEXT NOT NULL,
    accumulated_depreciation_account_id TEXT NOT NULL,
    settlement_account_id TEXT NOT NULL,
    acquisition_journal_entry_id TEXT NOT NULL,
    document_reference TEXT,
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, acquisition_journal_entry_id),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, asset_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, accumulated_depreciation_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, settlement_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, acquisition_journal_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX assets_org_date_idx ON assets(organization_id, acquisition_date);

CREATE TABLE asset_depreciations (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    depreciation_date TEXT NOT NULL CHECK (date(depreciation_date) = depreciation_date),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    depreciation_expense_account_id TEXT NOT NULL,
    journal_entry_id TEXT NOT NULL,
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, journal_entry_id),
    FOREIGN KEY (organization_id, asset_id) REFERENCES assets(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, depreciation_expense_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, journal_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX asset_depreciations_asset_idx ON asset_depreciations(organization_id, asset_id, depreciation_date);

CREATE TABLE liabilities (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    liability_type TEXT NOT NULL CHECK (liability_type IN ('loan', 'credit_card', 'other')),
    inception_date TEXT NOT NULL CHECK (date(inception_date) = inception_date),
    lender TEXT,
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    currency_code TEXT NOT NULL CHECK (length(currency_code) = 3),
    exchange_rate_micros INTEGER NOT NULL DEFAULT 1000000 CHECK (exchange_rate_micros > 0),
    principal_minor INTEGER NOT NULL CHECK (principal_minor > 0),
    base_principal_minor INTEGER NOT NULL CHECK (base_principal_minor > 0),
    liability_account_id TEXT NOT NULL,
    settlement_account_id TEXT NOT NULL,
    journal_entry_id TEXT NOT NULL,
    document_reference TEXT,
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, journal_entry_id),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, liability_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, settlement_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, journal_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX liabilities_org_date_idx ON liabilities(organization_id, inception_date, liability_type);

CREATE TABLE equity_movements (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    movement_type TEXT NOT NULL CHECK (movement_type IN ('contribution', 'withdrawal', 'capital', 'profit_allocation')),
    movement_date TEXT NOT NULL CHECK (date(movement_date) = movement_date),
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    equity_account_id TEXT NOT NULL,
    counterpart_account_id TEXT NOT NULL,
    journal_entry_id TEXT NOT NULL,
    document_reference TEXT,
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, journal_entry_id),
    FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, equity_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, counterpart_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, journal_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX equity_movements_org_date_idx ON equity_movements(organization_id, movement_date, movement_type);

CREATE TABLE receivables (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    document_reference TEXT,
    issue_date TEXT NOT NULL CHECK (date(issue_date) = issue_date),
    due_date TEXT NOT NULL CHECK (date(due_date) = due_date AND due_date >= issue_date),
    concept TEXT NOT NULL CHECK (length(trim(concept)) > 0),
    currency_code TEXT NOT NULL CHECK (length(currency_code) = 3),
    exchange_rate_micros INTEGER NOT NULL DEFAULT 1000000 CHECK (exchange_rate_micros > 0),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    tax_minor INTEGER NOT NULL DEFAULT 0 CHECK (tax_minor >= 0),
    total_minor INTEGER NOT NULL CHECK (total_minor = amount_minor + tax_minor),
    base_amount_minor INTEGER NOT NULL CHECK (base_amount_minor > 0),
    base_tax_minor INTEGER NOT NULL DEFAULT 0 CHECK (base_tax_minor >= 0),
    base_total_minor INTEGER NOT NULL CHECK (base_total_minor = base_amount_minor + base_tax_minor),
    receivable_account_id TEXT NOT NULL,
    income_account_id TEXT NOT NULL,
    tax_liability_account_id TEXT,
    journal_entry_id TEXT NOT NULL,
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK ((tax_minor = 0 AND tax_liability_account_id IS NULL) OR (tax_minor > 0 AND tax_liability_account_id IS NOT NULL)),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, journal_entry_id),
    FOREIGN KEY (organization_id, customer_id) REFERENCES customers(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, receivable_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, income_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, tax_liability_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, journal_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX receivables_org_due_idx ON receivables(organization_id, due_date);

CREATE TABLE receivable_payments (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    receivable_id TEXT NOT NULL,
    payment_date TEXT NOT NULL CHECK (date(payment_date) = payment_date),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    settlement_account_id TEXT NOT NULL,
    journal_entry_id TEXT NOT NULL,
    reference TEXT,
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, journal_entry_id),
    FOREIGN KEY (organization_id, receivable_id) REFERENCES receivables(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, settlement_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, journal_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX receivable_payments_receivable_idx ON receivable_payments(organization_id, receivable_id, payment_date);

CREATE TABLE payables (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    supplier_id TEXT NOT NULL,
    document_reference TEXT,
    issue_date TEXT NOT NULL CHECK (date(issue_date) = issue_date),
    due_date TEXT NOT NULL CHECK (date(due_date) = due_date AND due_date >= issue_date),
    concept TEXT NOT NULL CHECK (length(trim(concept)) > 0),
    source_kind TEXT NOT NULL CHECK (source_kind IN ('cost', 'expense', 'asset')),
    currency_code TEXT NOT NULL CHECK (length(currency_code) = 3),
    exchange_rate_micros INTEGER NOT NULL DEFAULT 1000000 CHECK (exchange_rate_micros > 0),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    tax_minor INTEGER NOT NULL DEFAULT 0 CHECK (tax_minor >= 0),
    total_minor INTEGER NOT NULL CHECK (total_minor = amount_minor + tax_minor),
    base_amount_minor INTEGER NOT NULL CHECK (base_amount_minor > 0),
    base_tax_minor INTEGER NOT NULL DEFAULT 0 CHECK (base_tax_minor >= 0),
    base_total_minor INTEGER NOT NULL CHECK (base_total_minor = base_amount_minor + base_tax_minor),
    payable_account_id TEXT NOT NULL,
    source_account_id TEXT NOT NULL,
    tax_asset_account_id TEXT,
    journal_entry_id TEXT NOT NULL,
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK ((tax_minor = 0 AND tax_asset_account_id IS NULL) OR (tax_minor > 0 AND tax_asset_account_id IS NOT NULL)),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, journal_entry_id),
    FOREIGN KEY (organization_id, supplier_id) REFERENCES suppliers(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, payable_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, source_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, tax_asset_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, journal_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX payables_org_due_idx ON payables(organization_id, due_date);

CREATE TABLE payable_payments (
    id TEXT PRIMARY KEY NOT NULL,
    organization_id TEXT NOT NULL,
    payable_id TEXT NOT NULL,
    payment_date TEXT NOT NULL CHECK (date(payment_date) = payment_date),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    settlement_account_id TEXT NOT NULL,
    journal_entry_id TEXT NOT NULL,
    reference TEXT,
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (organization_id, id),
    UNIQUE (organization_id, journal_entry_id),
    FOREIGN KEY (organization_id, payable_id) REFERENCES payables(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, settlement_account_id) REFERENCES accounts(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (organization_id, journal_entry_id) REFERENCES journal_entries(organization_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE INDEX payable_payments_payable_idx ON payable_payments(organization_id, payable_id, payment_date);

-- Operational rows must always reference an already-posted journal entry.
CREATE TRIGGER operations_posted_journal_guard
BEFORE INSERT ON operations FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM journal_entries e WHERE e.organization_id = NEW.organization_id AND e.id = NEW.journal_entry_id AND e.status = 'posted')
BEGIN SELECT RAISE(ABORT, 'operation_requires_posted_journal'); END;

CREATE TRIGGER assets_posted_journal_guard
BEFORE INSERT ON assets FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM journal_entries e WHERE e.organization_id = NEW.organization_id AND e.id = NEW.acquisition_journal_entry_id AND e.status = 'posted')
BEGIN SELECT RAISE(ABORT, 'asset_requires_posted_journal'); END;

CREATE TRIGGER asset_depreciations_posted_journal_guard
BEFORE INSERT ON asset_depreciations FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM journal_entries e WHERE e.organization_id = NEW.organization_id AND e.id = NEW.journal_entry_id AND e.status = 'posted')
BEGIN SELECT RAISE(ABORT, 'depreciation_requires_posted_journal'); END;

CREATE TRIGGER liabilities_posted_journal_guard
BEFORE INSERT ON liabilities FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM journal_entries e WHERE e.organization_id = NEW.organization_id AND e.id = NEW.journal_entry_id AND e.status = 'posted')
BEGIN SELECT RAISE(ABORT, 'liability_requires_posted_journal'); END;

CREATE TRIGGER equity_movements_posted_journal_guard
BEFORE INSERT ON equity_movements FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM journal_entries e WHERE e.organization_id = NEW.organization_id AND e.id = NEW.journal_entry_id AND e.status = 'posted')
BEGIN SELECT RAISE(ABORT, 'equity_movement_requires_posted_journal'); END;

CREATE TRIGGER receivables_posted_journal_guard
BEFORE INSERT ON receivables FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM journal_entries e WHERE e.organization_id = NEW.organization_id AND e.id = NEW.journal_entry_id AND e.status = 'posted')
BEGIN SELECT RAISE(ABORT, 'receivable_requires_posted_journal'); END;

CREATE TRIGGER receivable_payments_posted_journal_guard
BEFORE INSERT ON receivable_payments FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM journal_entries e WHERE e.organization_id = NEW.organization_id AND e.id = NEW.journal_entry_id AND e.status = 'posted')
BEGIN SELECT RAISE(ABORT, 'receivable_payment_requires_posted_journal'); END;

CREATE TRIGGER payables_posted_journal_guard
BEFORE INSERT ON payables FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM journal_entries e WHERE e.organization_id = NEW.organization_id AND e.id = NEW.journal_entry_id AND e.status = 'posted')
BEGIN SELECT RAISE(ABORT, 'payable_requires_posted_journal'); END;

CREATE TRIGGER payable_payments_posted_journal_guard
BEFORE INSERT ON payable_payments FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM journal_entries e WHERE e.organization_id = NEW.organization_id AND e.id = NEW.journal_entry_id AND e.status = 'posted')
BEGIN SELECT RAISE(ABORT, 'payable_payment_requires_posted_journal'); END;

-- Semantic account guards. These reinforce application-level account classification.
CREATE TRIGGER operations_primary_account_guard
BEFORE INSERT ON operations FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM accounts a
     WHERE a.organization_id = NEW.organization_id AND a.id = NEW.primary_account_id
       AND a.is_active = 1 AND a.is_postable = 1
       AND a.account_type = CASE NEW.operation_kind WHEN 'income' THEN 'income' WHEN 'cost' THEN 'cost' ELSE 'expense' END
)
BEGIN SELECT RAISE(ABORT, 'operation_primary_account_type_mismatch'); END;

CREATE TRIGGER receivables_account_guard
BEFORE INSERT ON receivables FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.receivable_account_id AND a.account_type='asset' AND a.is_active=1 AND a.is_postable=1)
  OR NOT EXISTS (SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.income_account_id AND a.account_type='income' AND a.is_active=1 AND a.is_postable=1)
BEGIN SELECT RAISE(ABORT, 'receivable_account_type_mismatch'); END;

CREATE TRIGGER payables_account_guard
BEFORE INSERT ON payables FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.payable_account_id AND a.account_type='liability' AND a.is_active=1 AND a.is_postable=1)
  OR NOT EXISTS (
      SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.source_account_id AND a.is_active=1 AND a.is_postable=1
       AND a.account_type = CASE NEW.source_kind WHEN 'cost' THEN 'cost' WHEN 'expense' THEN 'expense' ELSE 'asset' END
  )
BEGIN SELECT RAISE(ABORT, 'payable_account_type_mismatch'); END;

CREATE TRIGGER assets_account_guard
BEFORE INSERT ON assets FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.asset_account_id AND a.account_type='asset' AND a.normal_balance='debit' AND a.is_active=1 AND a.is_postable=1)
  OR NOT EXISTS (SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.accumulated_depreciation_account_id AND a.account_type='asset' AND a.normal_balance='credit' AND a.is_active=1 AND a.is_postable=1)
BEGIN SELECT RAISE(ABORT, 'asset_account_type_mismatch'); END;

CREATE TRIGGER liabilities_account_guard
BEFORE INSERT ON liabilities FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.liability_account_id AND a.account_type='liability' AND a.is_active=1 AND a.is_postable=1)
BEGIN SELECT RAISE(ABORT, 'liability_account_type_mismatch'); END;

CREATE TRIGGER equity_movements_account_guard
BEFORE INSERT ON equity_movements FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.equity_account_id AND a.account_type='equity' AND a.is_active=1 AND a.is_postable=1)
BEGIN SELECT RAISE(ABORT, 'equity_account_type_mismatch'); END;


CREATE TRIGGER operations_counterpart_guard
BEFORE INSERT ON operations FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.settlement_account_id
      AND a.is_active=1 AND a.is_postable=1
      AND (
        (NEW.operation_kind='income' AND a.account_type='asset') OR
        (NEW.operation_kind IN ('cost','expense') AND a.account_type IN ('asset','liability'))
      )
)
BEGIN SELECT RAISE(ABORT, 'operation_settlement_account_type_mismatch'); END;

CREATE TRIGGER operations_tax_account_guard
BEFORE INSERT ON operations FOR EACH ROW
WHEN NEW.tax_account_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.tax_account_id
      AND a.is_active=1 AND a.is_postable=1
      AND ((NEW.operation_kind='income' AND a.account_type='liability') OR (NEW.operation_kind IN ('cost','expense') AND a.account_type='asset'))
)
BEGIN SELECT RAISE(ABORT, 'operation_tax_account_type_mismatch'); END;

CREATE TRIGGER receivables_tax_account_guard
BEFORE INSERT ON receivables FOR EACH ROW
WHEN NEW.tax_liability_account_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.tax_liability_account_id AND a.account_type='liability' AND a.is_active=1 AND a.is_postable=1
)
BEGIN SELECT RAISE(ABORT, 'receivable_tax_account_type_mismatch'); END;

CREATE TRIGGER payables_tax_account_guard
BEFORE INSERT ON payables FOR EACH ROW
WHEN NEW.tax_asset_account_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.tax_asset_account_id AND a.account_type='asset' AND a.is_active=1 AND a.is_postable=1
)
BEGIN SELECT RAISE(ABORT, 'payable_tax_account_type_mismatch'); END;

CREATE TRIGGER receivable_payment_settlement_guard
BEFORE INSERT ON receivable_payments FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.settlement_account_id AND a.account_type='asset' AND a.is_active=1 AND a.is_postable=1
)
BEGIN SELECT RAISE(ABORT, 'receivable_payment_settlement_type_mismatch'); END;

CREATE TRIGGER payable_payment_settlement_guard
BEFORE INSERT ON payable_payments FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.settlement_account_id AND a.account_type='asset' AND a.is_active=1 AND a.is_postable=1
)
BEGIN SELECT RAISE(ABORT, 'payable_payment_settlement_type_mismatch'); END;

CREATE TRIGGER asset_settlement_guard
BEFORE INSERT ON assets FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.settlement_account_id AND a.account_type IN ('asset','liability') AND a.is_active=1 AND a.is_postable=1
)
BEGIN SELECT RAISE(ABORT, 'asset_settlement_type_mismatch'); END;

CREATE TRIGGER asset_depreciation_accounts_guard
BEFORE INSERT ON asset_depreciations FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.depreciation_expense_account_id AND a.account_type='expense' AND a.is_active=1 AND a.is_postable=1
)
 OR NOT EXISTS (
    SELECT 1 FROM assets x JOIN accounts a ON a.organization_id=x.organization_id AND a.id=x.accumulated_depreciation_account_id
     WHERE x.organization_id=NEW.organization_id AND x.id=NEW.asset_id AND a.account_type='asset' AND a.normal_balance='credit' AND a.is_active=1 AND a.is_postable=1
)
BEGIN SELECT RAISE(ABORT, 'asset_depreciation_account_type_mismatch'); END;

CREATE TRIGGER liability_settlement_guard
BEFORE INSERT ON liabilities FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.settlement_account_id AND a.account_type='asset' AND a.is_active=1 AND a.is_postable=1
)
BEGIN SELECT RAISE(ABORT, 'liability_settlement_type_mismatch'); END;

CREATE TRIGGER equity_counterpart_guard
BEFORE INSERT ON equity_movements FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.counterpart_account_id AND a.is_active=1 AND a.is_postable=1
      AND ((NEW.movement_type='profit_allocation' AND a.account_type='equity') OR (NEW.movement_type<>'profit_allocation' AND a.account_type='asset'))
)
BEGIN SELECT RAISE(ABORT, 'equity_counterpart_type_mismatch'); END;

-- Payments may not exceed the open amount. This prevents negative receivable/payable balances even through direct SQL.
CREATE TRIGGER receivable_payment_overpay_guard
BEFORE INSERT ON receivable_payments FOR EACH ROW
WHEN NEW.amount_minor > (
    SELECT r.base_total_minor - COALESCE((SELECT SUM(p.amount_minor) FROM receivable_payments p WHERE p.organization_id=r.organization_id AND p.receivable_id=r.id), 0)
      FROM receivables r WHERE r.organization_id=NEW.organization_id AND r.id=NEW.receivable_id
)
BEGIN SELECT RAISE(ABORT, 'receivable_payment_exceeds_open_balance'); END;

CREATE TRIGGER payable_payment_overpay_guard
BEFORE INSERT ON payable_payments FOR EACH ROW
WHEN NEW.amount_minor > (
    SELECT p.base_total_minor - COALESCE((SELECT SUM(pp.amount_minor) FROM payable_payments pp WHERE pp.organization_id=p.organization_id AND pp.payable_id=p.id), 0)
      FROM payables p WHERE p.organization_id=NEW.organization_id AND p.id=NEW.payable_id
)
BEGIN SELECT RAISE(ABORT, 'payable_payment_exceeds_open_balance'); END;

CREATE TRIGGER asset_depreciation_limit_guard
BEFORE INSERT ON asset_depreciations FOR EACH ROW
WHEN NEW.amount_minor > (
    SELECT (a.base_cost_minor - a.residual_value_minor) - COALESCE((SELECT SUM(d.amount_minor) FROM asset_depreciations d WHERE d.organization_id=a.organization_id AND d.asset_id=a.id), 0)
      FROM assets a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.asset_id
)
BEGIN SELECT RAISE(ABORT, 'asset_depreciation_exceeds_depreciable_base'); END;

-- Posted business records are immutable. Corrections must be represented by accounting reversals/adjustments plus a future explicit operational correction workflow.
CREATE TRIGGER operations_immutable BEFORE UPDATE ON operations BEGIN SELECT RAISE(ABORT, 'posted_operation_is_immutable'); END;
CREATE TRIGGER operations_delete_guard BEFORE DELETE ON operations BEGIN SELECT RAISE(ABORT, 'posted_operation_cannot_be_deleted'); END;
CREATE TRIGGER assets_immutable BEFORE UPDATE ON assets BEGIN SELECT RAISE(ABORT, 'asset_record_is_immutable'); END;
CREATE TRIGGER assets_delete_guard BEFORE DELETE ON assets BEGIN SELECT RAISE(ABORT, 'asset_record_cannot_be_deleted'); END;
CREATE TRIGGER asset_depreciations_immutable BEFORE UPDATE ON asset_depreciations BEGIN SELECT RAISE(ABORT, 'depreciation_record_is_immutable'); END;
CREATE TRIGGER asset_depreciations_delete_guard BEFORE DELETE ON asset_depreciations BEGIN SELECT RAISE(ABORT, 'depreciation_record_cannot_be_deleted'); END;
CREATE TRIGGER liabilities_immutable BEFORE UPDATE ON liabilities BEGIN SELECT RAISE(ABORT, 'liability_record_is_immutable'); END;
CREATE TRIGGER liabilities_delete_guard BEFORE DELETE ON liabilities BEGIN SELECT RAISE(ABORT, 'liability_record_cannot_be_deleted'); END;
CREATE TRIGGER equity_movements_immutable BEFORE UPDATE ON equity_movements BEGIN SELECT RAISE(ABORT, 'equity_movement_is_immutable'); END;
CREATE TRIGGER equity_movements_delete_guard BEFORE DELETE ON equity_movements BEGIN SELECT RAISE(ABORT, 'equity_movement_cannot_be_deleted'); END;
CREATE TRIGGER receivables_financial_immutable
BEFORE UPDATE OF customer_id, issue_date, due_date, concept, currency_code, exchange_rate_micros, amount_minor, tax_minor, total_minor, base_amount_minor, base_tax_minor, base_total_minor, receivable_account_id, income_account_id, tax_liability_account_id, journal_entry_id ON receivables
BEGIN SELECT RAISE(ABORT, 'receivable_financial_fields_are_immutable'); END;
CREATE TRIGGER receivables_delete_guard BEFORE DELETE ON receivables BEGIN SELECT RAISE(ABORT, 'receivable_cannot_be_deleted'); END;
CREATE TRIGGER receivable_payments_immutable BEFORE UPDATE ON receivable_payments BEGIN SELECT RAISE(ABORT, 'receivable_payment_is_immutable'); END;
CREATE TRIGGER receivable_payments_delete_guard BEFORE DELETE ON receivable_payments BEGIN SELECT RAISE(ABORT, 'receivable_payment_cannot_be_deleted'); END;
CREATE TRIGGER payables_financial_immutable
BEFORE UPDATE OF supplier_id, issue_date, due_date, concept, source_kind, currency_code, exchange_rate_micros, amount_minor, tax_minor, total_minor, base_amount_minor, base_tax_minor, base_total_minor, payable_account_id, source_account_id, tax_asset_account_id, journal_entry_id ON payables
BEGIN SELECT RAISE(ABORT, 'payable_financial_fields_are_immutable'); END;
CREATE TRIGGER payables_delete_guard BEFORE DELETE ON payables BEGIN SELECT RAISE(ABORT, 'payable_cannot_be_deleted'); END;
CREATE TRIGGER payable_payments_immutable BEFORE UPDATE ON payable_payments BEGIN SELECT RAISE(ABORT, 'payable_payment_is_immutable'); END;
CREATE TRIGGER payable_payments_delete_guard BEFORE DELETE ON payable_payments BEGIN SELECT RAISE(ABORT, 'payable_payment_cannot_be_deleted'); END;

CREATE VIEW receivables_summary AS
SELECT r.*,
       COALESCE((SELECT SUM(p.amount_minor) FROM receivable_payments p WHERE p.organization_id=r.organization_id AND p.receivable_id=r.id), 0) AS paid_minor,
       r.base_total_minor - COALESCE((SELECT SUM(p.amount_minor) FROM receivable_payments p WHERE p.organization_id=r.organization_id AND p.receivable_id=r.id), 0) AS pending_minor,
       CASE
         WHEN COALESCE((SELECT SUM(p.amount_minor) FROM receivable_payments p WHERE p.organization_id=r.organization_id AND p.receivable_id=r.id), 0) >= r.base_total_minor THEN 'paid'
         WHEN r.due_date < date('now', 'localtime') THEN 'overdue'
         WHEN COALESCE((SELECT SUM(p.amount_minor) FROM receivable_payments p WHERE p.organization_id=r.organization_id AND p.receivable_id=r.id), 0) > 0 THEN 'partially_paid'
         ELSE 'pending'
       END AS computed_status
  FROM receivables r;

CREATE VIEW payables_summary AS
SELECT p.*,
       COALESCE((SELECT SUM(pp.amount_minor) FROM payable_payments pp WHERE pp.organization_id=p.organization_id AND pp.payable_id=p.id), 0) AS paid_minor,
       p.base_total_minor - COALESCE((SELECT SUM(pp.amount_minor) FROM payable_payments pp WHERE pp.organization_id=p.organization_id AND pp.payable_id=p.id), 0) AS pending_minor,
       CASE
         WHEN COALESCE((SELECT SUM(pp.amount_minor) FROM payable_payments pp WHERE pp.organization_id=p.organization_id AND pp.payable_id=p.id), 0) >= p.base_total_minor THEN 'paid'
         WHEN p.due_date < date('now', 'localtime') THEN 'overdue'
         WHEN COALESCE((SELECT SUM(pp.amount_minor) FROM payable_payments pp WHERE pp.organization_id=p.organization_id AND pp.payable_id=p.id), 0) > 0 THEN 'partially_paid'
         ELSE 'pending'
       END AS computed_status
  FROM payables p;


CREATE TRIGGER asset_depreciation_date_guard
BEFORE INSERT ON asset_depreciations FOR EACH ROW
WHEN NEW.depreciation_date < (SELECT a.acquisition_date FROM assets a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.asset_id)
BEGIN SELECT RAISE(ABORT, 'depreciation_before_acquisition'); END;

CREATE TRIGGER asset_depreciation_installment_guard
BEFORE INSERT ON asset_depreciations FOR EACH ROW
WHEN (SELECT COUNT(*) FROM asset_depreciations d WHERE d.organization_id=NEW.organization_id AND d.asset_id=NEW.asset_id) >=
     (SELECT a.useful_life_months FROM assets a WHERE a.organization_id=NEW.organization_id AND a.id=NEW.asset_id)
BEGIN SELECT RAISE(ABORT, 'asset_useful_life_exhausted'); END;
