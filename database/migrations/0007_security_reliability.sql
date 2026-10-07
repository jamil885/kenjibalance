-- Ledgeria Phase 7: audit, documents, local credentials and backup metadata.
CREATE TABLE local_credentials(
 user_id TEXT PRIMARY KEY NOT NULL,password_hash TEXT NOT NULL CHECK(length(password_hash)>20),
 failed_attempts INTEGER NOT NULL DEFAULT 0 CHECK(failed_attempts>=0),locked_until TEXT,
 updated_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE documents(
 id TEXT PRIMARY KEY NOT NULL,organization_id TEXT NOT NULL,document_type TEXT NOT NULL CHECK(document_type IN('invoice','receipt','voucher','bank_statement','tax_document','other')),
 original_name TEXT NOT NULL,storage_path TEXT NOT NULL,sha256 TEXT NOT NULL,mime_type TEXT,size_bytes INTEGER NOT NULL CHECK(size_bytes>=0),
 created_by TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 UNIQUE(organization_id,id),UNIQUE(organization_id,sha256),FOREIGN KEY(organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,FOREIGN KEY(created_by) REFERENCES users(id) ON DELETE RESTRICT
);
CREATE TABLE document_links(
 id TEXT PRIMARY KEY NOT NULL,organization_id TEXT NOT NULL,document_id TEXT NOT NULL,target_kind TEXT NOT NULL CHECK(target_kind IN('journal_entry','operation','asset','receivable','payable','bank_transaction','reconciliation','tax_declaration')),
 target_id TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),UNIQUE(organization_id,document_id,target_kind,target_id),
 FOREIGN KEY(organization_id,document_id) REFERENCES documents(organization_id,id) ON DELETE CASCADE
);
CREATE INDEX document_links_target_idx ON document_links(organization_id,target_kind,target_id);
CREATE TABLE audit_logs(
 id TEXT PRIMARY KEY NOT NULL,organization_id TEXT,actor_user_id TEXT,action TEXT NOT NULL,object_type TEXT NOT NULL,object_id TEXT NOT NULL,
 old_value_json TEXT,new_value_json TEXT,source TEXT NOT NULL DEFAULT 'application' CHECK(source IN('application','database_trigger','system')),
 occurred_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 FOREIGN KEY(organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,FOREIGN KEY(actor_user_id) REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX audit_logs_org_time_idx ON audit_logs(organization_id,occurred_at DESC);
CREATE INDEX audit_logs_object_idx ON audit_logs(organization_id,object_type,object_id);
CREATE TABLE backups(
 id TEXT PRIMARY KEY NOT NULL,organization_id TEXT NOT NULL,backup_path TEXT NOT NULL,sha256 TEXT NOT NULL,encrypted INTEGER NOT NULL CHECK(encrypted IN(0,1)),
 app_version TEXT NOT NULL,schema_version INTEGER NOT NULL,status TEXT NOT NULL CHECK(status IN('created','verified','restored','failed')),
 created_by TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')),verified_at TEXT,restored_at TEXT,
 FOREIGN KEY(organization_id) REFERENCES organizations(id) ON DELETE RESTRICT,FOREIGN KEY(created_by) REFERENCES users(id) ON DELETE RESTRICT
);
-- Defense-in-depth audit for changes whose actor is available in the row.
CREATE TRIGGER audit_journal_post AFTER UPDATE OF status ON journal_entries WHEN NEW.status<>OLD.status BEGIN
 INSERT INTO audit_logs(id,organization_id,actor_user_id,action,object_type,object_id,old_value_json,new_value_json,source)
 VALUES('aud_'||lower(hex(randomblob(16))),NEW.organization_id,NEW.created_by,'status_change','journal_entry',NEW.id,json_object('status',OLD.status),json_object('status',NEW.status,'entryNumber',NEW.entry_number),'database_trigger');
END;
CREATE TRIGGER audit_period_status AFTER UPDATE OF status ON accounting_periods WHEN NEW.status<>OLD.status BEGIN
 INSERT INTO audit_logs(id,organization_id,action,object_type,object_id,old_value_json,new_value_json,source)
 VALUES('aud_'||lower(hex(randomblob(16))),NEW.organization_id,'status_change','accounting_period',NEW.id,json_object('status',OLD.status),json_object('status',NEW.status),'database_trigger');
END;
CREATE TRIGGER audit_reconciliation_complete AFTER UPDATE OF status ON reconciliations WHEN NEW.status='completed' AND OLD.status<>'completed' BEGIN
 INSERT INTO audit_logs(id,organization_id,actor_user_id,action,object_type,object_id,new_value_json,source)
 VALUES('aud_'||lower(hex(randomblob(16))),NEW.organization_id,NEW.created_by,'complete','reconciliation',NEW.id,json_object('differenceMinor',NEW.difference_minor),'database_trigger');
END;
CREATE TRIGGER audit_fiscal_profile_update AFTER UPDATE ON fiscal_profiles BEGIN
 INSERT INTO audit_logs(id,organization_id,action,object_type,object_id,old_value_json,new_value_json,source)
 VALUES('aud_'||lower(hex(randomblob(16))),NEW.organization_id,'update','fiscal_profile',NEW.id,json_object('taxpayerType',OLD.taxpayer_type,'itbmsApplicable',OLD.itbms_applicable),json_object('taxpayerType',NEW.taxpayer_type,'itbmsApplicable',NEW.itbms_applicable),'database_trigger');
END;

CREATE TRIGGER audit_document_create AFTER INSERT ON documents BEGIN
 INSERT INTO audit_logs(id,organization_id,actor_user_id,action,object_type,object_id,new_value_json,source)
 VALUES('aud_'||lower(hex(randomblob(16))),NEW.organization_id,NEW.created_by,'create','document',NEW.id,json_object('name',NEW.original_name,'sha256',NEW.sha256),'database_trigger');
END;
CREATE TRIGGER audit_backup_create AFTER INSERT ON backups BEGIN
 INSERT INTO audit_logs(id,organization_id,actor_user_id,action,object_type,object_id,new_value_json,source)
 VALUES('aud_'||lower(hex(randomblob(16))),NEW.organization_id,NEW.created_by,'create','backup',NEW.id,json_object('encrypted',NEW.encrypted,'schemaVersion',NEW.schema_version),'database_trigger');
END;
