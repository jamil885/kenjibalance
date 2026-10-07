import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "database" / "migrations"


class OperationsSqlTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys = ON")
        for name in ("0001_foundation.sql", "0002_accounting_engine.sql", "0003_operations.sql"):
            self.db.executescript((MIGRATIONS / name).read_text(encoding="utf-8"))
        self.db.execute("INSERT INTO users(id, display_name) VALUES ('u1', 'Test User')")
        self.db.execute("INSERT INTO organizations(id, legal_name) VALUES ('o1', 'Ledgeria Test')")
        self.db.execute("INSERT INTO organization_members(organization_id, user_id, role) VALUES ('o1','u1','owner')")
        self.db.execute("INSERT INTO accounting_periods(id,organization_id,name,starts_on,ends_on) VALUES ('p2026','o1','2026','2026-01-01','2026-12-31')")
        for args in [
            ("cash","1.1.02","Banco","asset","debit"),
            ("ar","1.1.03","Cuentas por cobrar","asset","debit"),
            ("taxasset","1.1.05","ITBMS acreditable","asset","debit"),
            ("fixed","1.2.01","Equipos","asset","debit"),
            ("accdep","1.2.06","Depreciación acumulada","asset","credit"),
            ("ap","2.1.01","Cuentas por pagar","liability","credit"),
            ("taxpay","2.1.03","Impuestos por pagar","liability","credit"),
            ("loan","2.2.01","Préstamos","liability","credit"),
            ("capital","3.1","Capital","equity","credit"),
            ("retained","3.4","Utilidades acumuladas","equity","credit"),
            ("result","3.5","Resultado del período","equity","credit"),
            ("income","4.1","Servicios","income","credit"),
            ("cost","5.1","Costo directo","cost","debit"),
            ("expense","6.3","Software","expense","debit"),
            ("depexp","6.7","Depreciación","expense","debit"),
        ]:
            self.account(*args)
        self.db.execute("INSERT INTO customers(id,organization_id,name) VALUES ('c1','o1','Cliente Uno')")
        self.db.execute("INSERT INTO suppliers(id,organization_id,name) VALUES ('s1','o1','Proveedor Uno')")
        self.db.commit()
        self.number = 1

    def tearDown(self):
        self.db.close()

    def account(self, account_id, code, name, account_type, normal_balance):
        self.db.execute("INSERT INTO accounts(id,organization_id,code,name,account_type,normal_balance) VALUES (?, 'o1', ?, ?, ?, ?)", (account_id, code, name, account_type, normal_balance))

    def posted_entry(self, entry_id, lines, date="2026-05-01"):
        self.db.execute("INSERT INTO journal_entries(id,organization_id,accounting_period_id,entry_date,description,entry_kind,status,base_currency,created_by) VALUES (?, 'o1','p2026',?,'Operational test','ordinary','draft','USD','u1')", (entry_id, date))
        for seq, (account, debit, credit) in enumerate(lines, 1):
            self.db.execute("INSERT INTO journal_entry_lines(id,organization_id,journal_entry_id,account_id,sequence,debit_minor,credit_minor,currency_code) VALUES (?, 'o1', ?, ?, ?, ?, ?, 'USD')", (f"{entry_id}-l{seq}", entry_id, account, seq, debit, credit))
        self.db.execute("UPDATE journal_entries SET entry_number=?,status='posted',posted_at='2026-05-01T12:00:00Z' WHERE id=?", (self.number, entry_id))
        self.number += 1

    def test_income_operation_requires_posted_balanced_ledger_entry(self):
        self.posted_entry("je-income", [("cash",10700,0),("income",0,10000),("taxpay",0,700)])
        self.db.execute("""INSERT INTO operations(id,organization_id,operation_kind,operation_date,counterparty_name,concept,currency_code,amount_minor,tax_minor,total_minor,base_amount_minor,base_tax_minor,base_total_minor,primary_account_id,settlement_account_id,tax_account_id,journal_entry_id,created_by)
            VALUES ('op1','o1','income','2026-05-01','Cliente','Servicio','USD',10000,700,10700,10000,700,10700,'income','cash','taxpay','je-income','u1')""")
        row = self.db.execute("SELECT operation_kind,total_minor,journal_entry_id FROM operations WHERE id='op1'").fetchone()
        self.assertEqual(row, ("income",10700,"je-income"))
        with self.assertRaisesRegex(sqlite3.IntegrityError, "posted_operation_is_immutable"):
            self.db.execute("UPDATE operations SET concept='Cambio' WHERE id='op1'")

    def test_operation_semantic_account_type_is_enforced(self):
        self.posted_entry("je-bad", [("cash",10000,0),("income",0,10000)])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "operation_primary_account_type_mismatch"):
            self.db.execute("""INSERT INTO operations(id,organization_id,operation_kind,operation_date,concept,currency_code,amount_minor,total_minor,base_amount_minor,base_total_minor,primary_account_id,settlement_account_id,journal_entry_id,created_by)
                VALUES ('bad','o1','expense','2026-05-01','Bad','USD',10000,10000,10000,10000,'income','cash','je-bad','u1')""")

    def test_business_record_cannot_reference_draft_journal(self):
        self.db.execute("INSERT INTO journal_entries(id,organization_id,accounting_period_id,entry_date,description,entry_kind,status,base_currency,created_by) VALUES ('draft','o1','p2026','2026-05-01','Draft','ordinary','draft','USD','u1')")
        self.db.execute("INSERT INTO journal_entry_lines(id,organization_id,journal_entry_id,account_id,sequence,debit_minor,credit_minor,currency_code) VALUES ('d1','o1','draft','cash',1,100,0,'USD')")
        self.db.execute("INSERT INTO journal_entry_lines(id,organization_id,journal_entry_id,account_id,sequence,debit_minor,credit_minor,currency_code) VALUES ('d2','o1','draft','income',2,0,100,'USD')")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "operation_requires_posted_journal"):
            self.db.execute("""INSERT INTO operations(id,organization_id,operation_kind,operation_date,concept,currency_code,amount_minor,total_minor,base_amount_minor,base_total_minor,primary_account_id,settlement_account_id,journal_entry_id,created_by)
                VALUES ('opdraft','o1','income','2026-05-01','Draft','USD',100,100,100,100,'income','cash','draft','u1')""")

    def test_asset_purchase_and_depreciation_are_bounded(self):
        self.posted_entry("je-asset", [("fixed",120000,0),("cash",0,120000)])
        self.db.execute("""INSERT INTO assets(id,organization_id,acquisition_date,description,currency_code,cost_minor,base_cost_minor,residual_value_minor,useful_life_months,depreciation_method,asset_account_id,accumulated_depreciation_account_id,settlement_account_id,acquisition_journal_entry_id,created_by)
            VALUES ('a1','o1','2026-01-01','Laptop','USD',120000,120000,0,12,'straight_line','fixed','accdep','cash','je-asset','u1')""")
        self.posted_entry("je-dep", [("depexp",10000,0),("accdep",0,10000)])
        self.db.execute("INSERT INTO asset_depreciations(id,organization_id,asset_id,depreciation_date,amount_minor,depreciation_expense_account_id,journal_entry_id,created_by) VALUES ('dep1','o1','a1','2026-02-01',10000,'depexp','je-dep','u1')")
        self.posted_entry("je-overdep", [("depexp",120000,0),("accdep",0,120000)])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "asset_depreciation_exceeds_depreciable_base"):
            self.db.execute("INSERT INTO asset_depreciations(id,organization_id,asset_id,depreciation_date,amount_minor,depreciation_expense_account_id,journal_entry_id,created_by) VALUES ('dep2','o1','a1','2026-03-01',120000,'depexp','je-overdep','u1')")

    def test_liability_and_equity_records_use_expected_accounts(self):
        self.posted_entry("je-loan", [("cash",500000,0),("loan",0,500000)])
        self.db.execute("INSERT INTO liabilities(id,organization_id,liability_type,inception_date,description,currency_code,principal_minor,base_principal_minor,liability_account_id,settlement_account_id,journal_entry_id,created_by) VALUES ('l1','o1','loan','2026-05-01','Préstamo','USD',500000,500000,'loan','cash','je-loan','u1')")
        self.posted_entry("je-cap", [("cash",100000,0),("capital",0,100000)])
        self.db.execute("INSERT INTO equity_movements(id,organization_id,movement_type,movement_date,description,amount_minor,equity_account_id,counterpart_account_id,journal_entry_id,created_by) VALUES ('e1','o1','capital','2026-05-01','Capital',100000,'capital','cash','je-cap','u1')")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM liabilities").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM equity_movements").fetchone()[0], 1)

    def test_receivable_partial_payment_full_payment_and_overpayment_guard(self):
        self.posted_entry("je-ar", [("ar",10700,0),("income",0,10000),("taxpay",0,700)])
        self.db.execute("""INSERT INTO receivables(id,organization_id,customer_id,issue_date,due_date,concept,currency_code,amount_minor,tax_minor,total_minor,base_amount_minor,base_tax_minor,base_total_minor,receivable_account_id,income_account_id,tax_liability_account_id,journal_entry_id,created_by)
            VALUES ('ar1','o1','c1','2026-05-01','2026-05-31','Factura','USD',10000,700,10700,10000,700,10700,'ar','income','taxpay','je-ar','u1')""")
        self.posted_entry("je-arp1", [("cash",5000,0),("ar",0,5000)])
        self.db.execute("INSERT INTO receivable_payments(id,organization_id,receivable_id,payment_date,amount_minor,settlement_account_id,journal_entry_id,created_by) VALUES ('arp1','o1','ar1','2026-05-10',5000,'cash','je-arp1','u1')")
        paid, pending, status = self.db.execute("SELECT paid_minor,pending_minor,computed_status FROM receivables_summary WHERE id='ar1'").fetchone()
        self.assertEqual((paid,pending,status), (5000,5700,"overdue"))
        self.posted_entry("je-arpbad", [("cash",5701,0),("ar",0,5701)])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "receivable_payment_exceeds_open_balance"):
            self.db.execute("INSERT INTO receivable_payments(id,organization_id,receivable_id,payment_date,amount_minor,settlement_account_id,journal_entry_id,created_by) VALUES ('arpbad','o1','ar1','2026-05-11',5701,'cash','je-arpbad','u1')")
        self.posted_entry("je-arp2", [("cash",5700,0),("ar",0,5700)])
        self.db.execute("INSERT INTO receivable_payments(id,organization_id,receivable_id,payment_date,amount_minor,settlement_account_id,journal_entry_id,created_by) VALUES ('arp2','o1','ar1','2026-05-12',5700,'cash','je-arp2','u1')")
        self.assertEqual(self.db.execute("SELECT pending_minor,computed_status FROM receivables_summary WHERE id='ar1'").fetchone(), (0,"paid"))

    def test_payable_partial_payment_and_overpayment_guard(self):
        self.posted_entry("je-ap", [("expense",10000,0),("taxasset",700,0),("ap",0,10700)])
        self.db.execute("""INSERT INTO payables(id,organization_id,supplier_id,issue_date,due_date,concept,source_kind,currency_code,amount_minor,tax_minor,total_minor,base_amount_minor,base_tax_minor,base_total_minor,payable_account_id,source_account_id,tax_asset_account_id,journal_entry_id,created_by)
            VALUES ('ap1','o1','s1','2026-05-01','2026-05-31','Software','expense','USD',10000,700,10700,10000,700,10700,'ap','expense','taxasset','je-ap','u1')""")
        self.posted_entry("je-app1", [("ap",4000,0),("cash",0,4000)])
        self.db.execute("INSERT INTO payable_payments(id,organization_id,payable_id,payment_date,amount_minor,settlement_account_id,journal_entry_id,created_by) VALUES ('app1','o1','ap1','2026-05-10',4000,'cash','je-app1','u1')")
        self.assertEqual(self.db.execute("SELECT paid_minor,pending_minor,computed_status FROM payables_summary WHERE id='ap1'").fetchone(), (4000,6700,"overdue"))
        self.posted_entry("je-appbad", [("ap",6701,0),("cash",0,6701)])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "payable_payment_exceeds_open_balance"):
            self.db.execute("INSERT INTO payable_payments(id,organization_id,payable_id,payment_date,amount_minor,settlement_account_id,journal_entry_id,created_by) VALUES ('appbad','o1','ap1','2026-05-11',6701,'cash','je-appbad','u1')")

    def test_phase_guard_keeps_banking_and_fiscal_out(self):
        tables = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        forbidden = {"bank_accounts", "bank_transactions", "reconciliations", "import_batches", "tax_rules", "tax_declarations"}
        self.assertFalse(tables & forbidden)


if __name__ == "__main__":
    unittest.main()
