-- Ledgeria Phase 5: Reporting metadata only.
-- Financial statement balances remain derived from posted journal entries.

CREATE TABLE cash_flow_account_roles (
    organization_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('operating','investing','financing','unclassified')),
    notes TEXT,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (organization_id, account_id),
    FOREIGN KEY (organization_id, account_id) REFERENCES accounts(organization_id, id) ON DELETE CASCADE
);
CREATE INDEX cash_flow_roles_org_role_idx ON cash_flow_account_roles(organization_id, role);

CREATE TRIGGER cash_flow_role_no_bank_cash_account
BEFORE INSERT ON cash_flow_account_roles
WHEN EXISTS (
    SELECT 1 FROM bank_accounts b
     WHERE b.organization_id=NEW.organization_id AND b.ledger_account_id=NEW.account_id
)
BEGIN
    SELECT RAISE(ABORT, 'cash_flow_role_must_classify_counterpart_account');
END;
