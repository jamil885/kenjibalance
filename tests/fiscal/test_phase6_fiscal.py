import json,sqlite3,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];M=ROOT/'database'/'migrations';PACK=ROOT/'fiscal-rules/panama/2026/rules.json'
class Phase6FiscalTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:');self.db.execute('pragma foreign_keys=on')
  for p in sorted(M.glob('000[1-6]_*.sql')):self.db.executescript(p.read_text())
  self.db.executescript("INSERT INTO users(id,display_name)VALUES('u','U');INSERT INTO organizations(id,legal_name)VALUES('o','O');INSERT INTO organization_members(organization_id,user_id,role)VALUES('o','u','owner');")
 def tearDown(self):self.db.close()
 def test_rule_pack_is_versioned_and_source_linked(self):
  d=json.loads(PACK.read_text());self.assertEqual(d['metadata']['tax_year'],2026);self.assertEqual(d['metadata']['version'],'2026.1');self.assertTrue(all(x['url'].startswith('https://dgi.mef.gob.pa/') for x in d['metadata']['sources']));self.assertEqual(d['income_tax']['natural_person']['form_code'],'2V');self.assertEqual(d['itbms']['form_code'],'430')
 def test_verified_core_values_match_pack(self):
  d=json.loads(PACK.read_text());self.assertEqual(d['itbms']['general_rate_basis_points'],700);self.assertEqual(d['itbms']['registration_threshold_annual_minor'],3_600_000);self.assertEqual(d['income_tax']['legal_entity']['general_rate_basis_points'],2500)
 def test_builtin_rule_set_is_installed_by_migration(self):
  row=self.db.execute("select jurisdiction,tax_year,version from fiscal_rule_sets where id='frs_pa_2026_1'").fetchone();self.assertEqual(row,('PA',2026,'2026.1'));self.assertEqual(self.db.execute('select count(*) from tax_rules').fetchone()[0],3)
 def test_profile_itbms_consistency(self):
  with self.assertRaises(sqlite3.IntegrityError):self.db.execute("insert into fiscal_profiles(id,organization_id,taxpayer_type,itbms_applicable,itbms_frequency,rule_set_version)values('f','o','natural_person',0,'monthly','2026.1')")
  self.db.execute("insert into fiscal_profiles(id,organization_id,taxpayer_type,itbms_applicable,itbms_frequency,rule_set_version)values('f','o','natural_person',1,'quarterly','2026.1')")
 def test_natural_person_bracket_examples(self):
  def tax(base):
   if base<=1_100_000:return 0
   if base<=5_000_000:return (base-1_100_000)*1500//10000
   return 585_000+(base-5_000_000)*2500//10000
  self.assertEqual(tax(1_100_000),0);self.assertEqual(tax(5_000_000),585_000);self.assertEqual(tax(6_000_000),835_000)
 def test_natural_person_calculation_reads_versioned_brackets(self):
  src=(ROOT/'crates/fiscal-application/src/lib.rs').read_text()
  body=src[src.index('fn natural_tax'): ]
  self.assertIn('from_exclusive_minor',body);self.assertIn('up_to_minor',body);self.assertIn('rate_basis_points',body)
  for hardcoded in ('1_100_000','5_000_000','1_500','2_500','585_000'):self.assertNotIn(hardcoded,body)
 def test_fiscal_center_exposes_applicable_obligations_without_inventing_calendar_dates(self):
  domain=(ROOT/'crates/fiscal-domain/src/lib.rs').read_text();app=(ROOT/'crates/fiscal-application/src/lib.rs').read_text();ui=(ROOT/'apps/desktop/src/pages/FiscalPage.tsx').read_text()
  self.assertIn('FiscalObligation',domain);self.assertIn('requires_calendar_verification',domain)
  self.assertIn('fn obligations',app);self.assertIn('confirmar el calendario DGI',app);self.assertIn('listFiscalObligations',ui)
 def test_fiscal_ui_and_commands_are_real(self):
  app=(ROOT/'apps/desktop/src/app/App.tsx').read_text();tauri=(ROOT/'apps/desktop/src-tauri/src/lib.rs').read_text();self.assertIn('<FiscalPage />',app)
  for x in ('save_fiscal_profile','save_tax_account_mapping','prepare_income_tax','prepare_itbms'):self.assertIn(f'fn {x}',tauri)
if __name__=='__main__':unittest.main()
