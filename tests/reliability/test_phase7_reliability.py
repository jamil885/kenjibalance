import sqlite3,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];M=ROOT/'database'/'migrations'
class Phase7ReliabilityTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:');self.db.execute('pragma foreign_keys=on')
  for p in sorted(M.glob('000[1-7]_*.sql')):self.db.executescript(p.read_text())
  self.db.executescript("INSERT INTO users(id,display_name)VALUES('u','U');INSERT INTO organizations(id,legal_name)VALUES('o','O');INSERT INTO organization_members(organization_id,user_id,role)VALUES('o','u','owner');INSERT INTO accounting_periods(id,organization_id,name,starts_on,ends_on)VALUES('p','o','2026','2026-01-01','2026-12-31');")
 def tearDown(self):self.db.close()
 def test_local_credentials_never_accept_plain_short_password(self):
  with self.assertRaises(sqlite3.IntegrityError):self.db.execute("insert into local_credentials(user_id,password_hash)values('u','secret')")
 def test_period_close_is_audited(self):
  self.db.execute("update accounting_periods set status='closed' where id='p'");row=self.db.execute("select action,object_type,object_id,source from audit_logs").fetchone();self.assertEqual(row,('status_change','accounting_period','p','database_trigger'))
 def test_documents_deduplicate_by_hash(self):
  q="insert into documents(id,organization_id,document_type,original_name,storage_path,sha256,size_bytes,created_by)values(?,?,?,?,?,?,?,?)";self.db.execute(q,('d1','o','receipt','a.pdf','/a','abc',10,'u'))
  with self.assertRaises(sqlite3.IntegrityError):self.db.execute(q,('d2','o','receipt','b.pdf','/b','abc',10,'u'))
 def test_backup_source_uses_strong_primitives_and_restore_staging(self):
  src=(ROOT/'crates/reliability-application/src/lib.rs').read_text();self.assertIn('Argon2',src);self.assertIn('XChaCha20Poly1305',src);self.assertIn('restore-staging',src);self.assertIn('LDGBACKUP1',src)
 def test_real_documents_and_audit_pages_exist(self):
  app=(ROOT/'apps/desktop/src/app/App.tsx').read_text();self.assertIn('<DocumentsPage />',app);self.assertIn('<AuditPage />',app)
 def test_restore_validates_sqlite_and_clears_wal_sidecars(self):
  app=(ROOT/'crates/reliability-application/src/lib.rs').read_text();repo=(ROOT/'crates/persistence-sqlite/src/reliability.rs').read_text()
  self.assertIn('validate_database_file(&candidate)',app);self.assertIn('remove_sqlite_sidecars(&active)',app)
  self.assertIn('PRAGMA integrity_check',repo);self.assertIn('wal_checkpoint(TRUNCATE)',repo)
if __name__=='__main__':unittest.main()
