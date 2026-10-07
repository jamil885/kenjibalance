import sqlite3,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];M=ROOT/'database'/'migrations'
class Phase5ReportingTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:');self.db.execute('pragma foreign_keys=on')
  for n in ('0001_foundation.sql','0002_accounting_engine.sql','0003_operations.sql','0004_banking.sql','0005_reporting.sql'):self.db.executescript((M/n).read_text())
  self.db.executescript("INSERT INTO users(id,display_name)VALUES('u','U');INSERT INTO organizations(id,legal_name)VALUES('o','O');INSERT INTO organization_members(organization_id,user_id,role)VALUES('o','u','owner');INSERT INTO accounting_periods(id,organization_id,name,starts_on,ends_on)VALUES('p','o','2026','2026-01-01','2026-12-31');INSERT INTO accounts(id,organization_id,code,name,account_type,normal_balance)VALUES('cash','o','1.1','Bank','asset','debit'),('income','o','4.1','Income','income','credit'),('exp','o','6.1','Expense','expense','debit');INSERT INTO bank_accounts(id,organization_id,name,account_type,currency_code,ledger_account_id,opening_balance_date)VALUES('ba','o','Bank','checking','USD','cash','2026-01-01');")
 def tearDown(self):self.db.close()
 def test_only_cash_flow_classification_is_persisted(self):
  tables={r[0] for r in self.db.execute("select name from sqlite_master where type='table'")};self.assertIn('cash_flow_account_roles',tables);self.assertNotIn('report_snapshots',tables);self.assertNotIn('financial_statement_balances',tables)
 def test_cash_account_cannot_be_classified_as_counterpart(self):
  with self.assertRaisesRegex(sqlite3.IntegrityError,'cash_flow_role_must_classify_counterpart_account'):self.db.execute("insert into cash_flow_account_roles values('o','cash','operating',NULL,strftime('%Y-%m-%dT%H:%M:%fZ','now'))")
  self.db.execute("insert into cash_flow_account_roles(organization_id,account_id,role)values('o','exp','operating')")
 def test_reporting_source_reads_posted_ledger(self):
  src=(ROOT/'crates/persistence-sqlite/src/reporting.rs').read_text();self.assertIn("journal_entry_lines",src);self.assertIn("e.status IN ('posted','reversed')",src);self.assertIn('equation_difference_minor',src)
 def test_balance_sheet_is_as_of_and_cash_flow_avoids_arbitrary_classification(self):
  src=(ROOT/'crates/persistence-sqlite/src/reporting.rs').read_text()
  self.assertIn('e.entry_date <= ?3',src)
  self.assertIn("account_type IN ('checking', 'savings', 'cash')",src)
  self.assertIn("COUNT(cr.role)=1",src)
  self.assertIn("ELSE 'unclassified'",src)
 def test_exporters_cover_required_formats(self):
  src=(ROOT/'crates/exporting-domain/src/lib.rs').read_text();
  for x in ('Csv','Xlsx','Pdf','Json'):self.assertIn(x,src)
if __name__=='__main__':unittest.main()
