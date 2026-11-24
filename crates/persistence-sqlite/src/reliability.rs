use crate::open_configured;
use ledgeria_reliability_application::ReliabilityRepository;
use ledgeria_reliability_domain::{AuditEvent, BackupRecord, DocumentRecord};
use rusqlite::{Connection, OptionalExtension, params};
use std::path::PathBuf;
pub struct SqliteReliabilityRepository {
    path: PathBuf,
}
impl SqliteReliabilityRepository {
    pub fn new(path: PathBuf) -> Self {
        Self { path }
    }
    fn c(&self) -> Result<Connection, String> {
        open_configured(&self.path).map_err(|e| e.to_string())
    }
}
impl ReliabilityRepository for SqliteReliabilityRepository {
    fn new_id(&self, prefix: &str) -> Result<String, String> {
        self.c()?
            .query_row(
                "SELECT ?1 || '_' || lower(hex(randomblob(16)))",
                params![prefix],
                |r| r.get(0),
            )
            .map_err(|e| e.to_string())
    }
    fn schema_version(&self) -> Result<i64, String> {
        self.c()?
            .query_row(
                "SELECT COALESCE(MAX(version),0) FROM schema_migrations",
                [],
                |r| r.get(0),
            )
            .map_err(|e| e.to_string())
    }
    fn database_path(&self) -> PathBuf {
        self.path.clone()
    }
    fn checkpoint(&self) -> Result<(), String> {
        self.c()?
            .execute_batch("PRAGMA wal_checkpoint(TRUNCATE);")
            .map_err(|e| e.to_string())
    }
    fn validate_database_file(&self, path: &std::path::Path) -> Result<(), String> {
        let c = Connection::open(path).map_err(|e| e.to_string())?;
        let result: String = c
            .query_row("PRAGMA integrity_check", [], |r| r.get(0))
            .map_err(|e| e.to_string())?;
        if result == "ok" {
            Ok(())
        } else {
            Err(format!("sqlite integrity_check: {result}"))
        }
    }
    fn list_audit(&self, org: &str, limit: i64) -> Result<Vec<AuditEvent>, String> {
        let c = self.c()?;
        let mut st=c.prepare("SELECT id,organization_id,actor_user_id,action,object_type,object_id,old_value_json,new_value_json,source,occurred_at FROM audit_logs WHERE organization_id=?1 ORDER BY occurred_at DESC LIMIT ?2").map_err(|e|e.to_string())?;
        let rows = st
            .query_map(params![org, limit], |r| {
                Ok(AuditEvent {
                    id: r.get(0)?,
                    organization_id: r.get(1)?,
                    actor_user_id: r.get(2)?,
                    action: r.get(3)?,
                    object_type: r.get(4)?,
                    object_id: r.get(5)?,
                    old_value_json: r.get(6)?,
                    new_value_json: r.get(7)?,
                    source: r.get(8)?,
                    occurred_at: r.get(9)?,
                })
            })
            .map_err(|e| e.to_string())?;
        rows.map(|x| x.map_err(|e| e.to_string())).collect()
    }
    fn find_document_by_hash(
        &self,
        org: &str,
        hash: &str,
    ) -> Result<Option<DocumentRecord>, String> {
        self.c()?.query_row("SELECT id,organization_id,document_type,original_name,storage_path,sha256,mime_type,size_bytes,created_by FROM documents WHERE organization_id=?1 AND sha256=?2",params![org,hash],|r|Ok(DocumentRecord{id:r.get(0)?,organization_id:r.get(1)?,document_type:r.get(2)?,original_name:r.get(3)?,storage_path:r.get(4)?,sha256:r.get(5)?,mime_type:r.get(6)?,size_bytes:r.get(7)?,created_by:r.get(8)?})).optional().map_err(|e|e.to_string())
    }
    fn save_document(&self, d: &DocumentRecord) -> Result<(), String> {
        self.c()?.execute("INSERT INTO documents(id,organization_id,document_type,original_name,storage_path,sha256,mime_type,size_bytes,created_by)VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9)",params![d.id,d.organization_id,d.document_type,d.original_name,d.storage_path,d.sha256,d.mime_type,d.size_bytes,d.created_by]).map_err(|e|e.to_string())?;
        Ok(())
    }

    fn list_documents(&self, org: &str) -> Result<Vec<DocumentRecord>, String> {
        let c = self.c()?;
        let mut st=c.prepare("SELECT id,organization_id,document_type,original_name,storage_path,sha256,mime_type,size_bytes,created_by FROM documents WHERE organization_id=?1 ORDER BY created_at DESC").map_err(|e|e.to_string())?;
        let rows = st
            .query_map(params![org], |r| {
                Ok(DocumentRecord {
                    id: r.get(0)?,
                    organization_id: r.get(1)?,
                    document_type: r.get(2)?,
                    original_name: r.get(3)?,
                    storage_path: r.get(4)?,
                    sha256: r.get(5)?,
                    mime_type: r.get(6)?,
                    size_bytes: r.get(7)?,
                    created_by: r.get(8)?,
                })
            })
            .map_err(|e| e.to_string())?;
        rows.map(|x| x.map_err(|e| e.to_string())).collect()
    }
    fn link_document(
        &self,
        id: &str,
        org: &str,
        document_id: &str,
        target_kind: &str,
        target_id: &str,
    ) -> Result<(), String> {
        self.c()?.execute("INSERT INTO document_links(id,organization_id,document_id,target_kind,target_id) VALUES(?1,?2,?3,?4,?5)",params![id,org,document_id,target_kind,target_id]).map_err(|e|e.to_string())?;
        Ok(())
    }

    fn save_password_hash(&self, user_id: &str, password_hash: &str) -> Result<(), String> {
        self.c()?.execute("INSERT INTO local_credentials(user_id,password_hash)VALUES(?1,?2) ON CONFLICT(user_id) DO UPDATE SET password_hash=excluded.password_hash,failed_attempts=0,locked_until=NULL,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')",params![user_id,password_hash]).map_err(|e|e.to_string())?;
        Ok(())
    }
    fn password_hash(&self, user_id: &str) -> Result<Option<String>, String> {
        self.c()?
            .query_row(
                "SELECT password_hash FROM local_credentials WHERE user_id=?1",
                params![user_id],
                |r| r.get(0),
            )
            .optional()
            .map_err(|e| e.to_string())
    }
    fn save_backup(&self, b: &BackupRecord) -> Result<(), String> {
        self.c()?.execute("INSERT INTO backups(id,organization_id,backup_path,sha256,encrypted,app_version,schema_version,status,created_by,verified_at)VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",params![b.id,b.organization_id,b.backup_path,b.sha256,b.encrypted as i64,b.app_version,b.schema_version,b.status,b.created_by]).map_err(|e|e.to_string())?;
        Ok(())
    }
}
