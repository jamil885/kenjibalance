import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "database" / "migrations"


class BankingSqlTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys = ON")
        for name in ("0001_foundation.sql", "0002_accounting_engine.sql", "0003_operations.sql", "0004_banking.sql"):
            self.db.executescript((MIGRATIONS / name).read_text(encoding="utf-8"))
        self.db.execute("INSERT INTO users(id, display_name) VALUES ('u1','User')")
        self.db.execute("INSERT INTO organizations(id, legal_name) VALUES ('o1','Ledgeria Test')")
        self.db.execute("INSERT INTO organization_members(organization_id,user_id,role) VALUES ('o1','u1','owner')")
        self.db.execute("INSERT INTO accounting_periods(id,organization_id,name,starts_on,ends_on) VALUES ('p1','o1','2026','2026-01-01','2026-12-31')")
        self.account("bankgl", "1.1.02", "Banco", "asset", "debit")
        self.account("cardgl", "2.1.02", "Tarjeta", "liability", "credit")
        self.account("expense", "6.1", "Gasto", "expense", "debit")
        self.db.execute("INSERT INTO bank_accounts(id,organization_id,name,account_type,currency_code,ledger_account_id,opening_balance_minor,opening_balance_date) VALUES ('ba1','o1','Banco principal','checking','USD','bankgl',0,'2026-01-01')")
        self.db.commit()
        self.entry_number = 1

    def tearDown(self):
        self.db.close()

    def account(self, account_id, code, name, account_type, normal_balance):
        self.db.execute("INSERT INTO accounts(id,organization_id,code,name,account_type,normal_balance) VALUES (?, 'o1', ?, ?, ?, ?)", (account_id, code, name, account_type, normal_balance))

    def posted_entry(self, entry_id, date, lines):
        self.db.execute("INSERT INTO journal_entries(id,organization_id,accounting_period_id,entry_date,description,entry_kind,status,base_currency,created_by) VALUES (?, 'o1','p1',?,'Test','ordinary','draft','USD','u1')", (entry_id, date))
        ids = []
        for seq, (account, debit, credit) in enumerate(lines, 1):
            line_id = f"{entry_id}-l{seq}"
            ids.append(line_id)
            self.db.execute("INSERT INTO journal_entry_lines(id,organization_id,journal_entry_id,account_id,sequence,debit_minor,credit_minor,currency_code) VALUES (?, 'o1', ?, ?, ?, ?, ?, 'USD')", (line_id, entry_id, account, seq, debit, credit))
        self.db.execute("UPDATE journal_entries SET entry_number=?,status='posted',posted_at='2026-06-01T12:00:00Z' WHERE id=?", (self.entry_number, entry_id))
        self.entry_number += 1
        return ids

    def preview_batch(self, batch="b1", row="r1", fingerprint="fp1", amount=10000, direction="outflow"):
        self.db.execute("INSERT INTO bank_import_batches(id,organization_id,bank_account_id,source_file_name,source_file_hash,source_format,column_mapping_json,total_rows,valid_rows,created_by) VALUES (?, 'o1','ba1','statement.csv','1234567890abcdef','csv','{}',1,1,'u1')", (batch,))
        self.db.execute("INSERT INTO bank_import_rows(id,organization_id,import_batch_id,source_row_number,raw_json,transaction_date,description,direction,amount_minor,fingerprint,validation_status,selected) VALUES (?, 'o1', ?,2,'[]','2026-06-01','Compra',?,?,?,'valid',1)", (row, batch, direction, amount, fingerprint))

    def test_bank_account_type_guard(self):
        with self.assertRaisesRegex(sqlite3.IntegrityError, "bank_account_requires_asset_ledger_account"):
            self.db.execute("INSERT INTO bank_accounts(id,organization_id,name,account_type,currency_code,ledger_account_id,opening_balance_date) VALUES ('bad','o1','Bad','checking','USD','cardgl','2026-01-01')")
        self.db.execute("INSERT INTO bank_accounts(id,organization_id,name,account_type,currency_code,ledger_account_id,opening_balance_date) VALUES ('card','o1','Card','credit_card','USD','cardgl','2026-01-01')")

    def test_import_cannot_bypass_preview(self):
        with self.assertRaisesRegex(sqlite3.IntegrityError, "bank_import_requires_previewed_valid_row"):
            self.db.execute("INSERT INTO bank_transactions(id,organization_id,bank_account_id,transaction_date,description,direction,amount_minor,source_kind,import_batch_id,import_row_id,created_by) VALUES ('bt','o1','ba1','2026-06-01','Compra','outflow',10000,'import','missing','missing','u1')")
        self.preview_batch()
        self.db.execute("INSERT INTO bank_transactions(id,organization_id,bank_account_id,transaction_date,description,direction,amount_minor,source_kind,import_batch_id,import_row_id,fingerprint,created_by) VALUES ('bt1','o1','ba1','2026-06-01','Compra','outflow',10000,'import','b1','r1','fp1','u1')")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM bank_transactions").fetchone()[0], 1)

    def test_possible_duplicate_is_detectable_but_not_hard_unique(self):
        self.preview_batch("b1","r1","same")
        self.db.execute("INSERT INTO bank_transactions(id,organization_id,bank_account_id,transaction_date,description,direction,amount_minor,source_kind,import_batch_id,import_row_id,fingerprint,created_by) VALUES ('bt1','o1','ba1','2026-06-01','Compra','outflow',10000,'import','b1','r1','same','u1')")
        self.db.execute("UPDATE bank_import_batches SET status='imported' WHERE id='b1'")
        self.preview_batch("b2","r2","same")
        # fingerprint intentionally not unique: duplicate review is a preview heuristic, not a destructive DB assumption
        self.db.execute("INSERT INTO bank_transactions(id,organization_id,bank_account_id,transaction_date,description,direction,amount_minor,source_kind,import_batch_id,import_row_id,fingerprint,created_by) VALUES ('bt2','o1','ba1','2026-06-01','Compra','outflow',10000,'import','b2','r2','same','u1')")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM bank_transactions WHERE fingerprint='same'").fetchone()[0], 2)

    def test_match_requires_same_ledger_account_amount_and_direction(self):
        self.db.execute("INSERT INTO bank_transactions(id,organization_id,bank_account_id,transaction_date,description,direction,amount_minor,source_kind,created_by) VALUES ('bt1','o1','ba1','2026-06-01','Compra','outflow',10000,'manual','u1')")
        lines = self.posted_entry("je1", "2026-06-01", [("expense",10000,0),("bankgl",0,10000)])
        self.db.execute("INSERT INTO bank_transaction_matches(id,organization_id,bank_transaction_id,journal_entry_line_id,matched_by) VALUES ('m1','o1','bt1',?,'u1')", (lines[1],))
        row = self.db.execute("SELECT is_matched,journal_entry_line_id FROM bank_transactions_status WHERE id='bt1'").fetchone()
        self.assertEqual(row, (1, lines[1]))
        self.db.execute("INSERT INTO bank_transactions(id,organization_id,bank_account_id,transaction_date,description,direction,amount_minor,source_kind,created_by) VALUES ('bt2','o1','ba1','2026-06-01','Otra','outflow',9000,'manual','u1')")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "bank_match_amount_or_direction_mismatch"):
            self.db.execute("INSERT INTO bank_transaction_matches(id,organization_id,bank_transaction_id,journal_entry_line_id,matched_by) VALUES ('m2','o1','bt2',?,'u1')", (lines[1],))

    def test_completed_reconciliation_freezes_matches_and_history(self):
        self.db.execute("INSERT INTO bank_transactions(id,organization_id,bank_account_id,transaction_date,description,direction,amount_minor,source_kind,created_by) VALUES ('bt1','o1','ba1','2026-06-01','Compra','outflow',10000,'manual','u1')")
        lines = self.posted_entry("je1", "2026-06-01", [("expense",10000,0),("bankgl",0,10000)])
        self.db.execute("INSERT INTO bank_transaction_matches(id,organization_id,bank_transaction_id,journal_entry_line_id,matched_by) VALUES ('m1','o1','bt1',?,'u1')", (lines[1],))
        self.db.execute("INSERT INTO reconciliations(id,organization_id,bank_account_id,starts_on,ends_on,statement_ending_balance_minor,ledger_ending_balance_minor,difference_minor,status,created_by,completed_at) VALUES ('rec','o1','ba1','2026-06-01','2026-06-30',-10000,-10000,0,'completed','u1','2026-06-30T23:00:00Z')")
        self.db.execute("INSERT INTO reconciliation_items(id,organization_id,reconciliation_id,bank_transaction_id,journal_entry_line_id,amount_minor,direction) VALUES ('ri','o1','rec','bt1',?,10000,'outflow')", (lines[1],))
        self.assertEqual(self.db.execute("SELECT is_reconciled FROM bank_transactions_status WHERE id='bt1'").fetchone()[0], 1)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "reconciled_match_is_immutable"):
            self.db.execute("DELETE FROM bank_transaction_matches WHERE id='m1'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "completed_reconciliation_is_immutable"):
            self.db.execute("UPDATE reconciliations SET notes='changed' WHERE id='rec'")

    def test_phase_guard_keeps_reports_exports_and_fiscal_out(self):
        tables = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        forbidden = {"tax_rules","tax_periods","tax_declarations","report_snapshots","export_jobs"}
        self.assertFalse(tables & forbidden)


if __name__ == "__main__":
    unittest.main()
