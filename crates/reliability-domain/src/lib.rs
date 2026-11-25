use serde::{Deserialize, Serialize};
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AuditEvent {
    pub id: String,
    pub organization_id: Option<String>,
    pub actor_user_id: Option<String>,
    pub action: String,
    pub object_type: String,
    pub object_id: String,
    pub old_value_json: Option<String>,
    pub new_value_json: Option<String>,
    pub source: String,
    pub occurred_at: String,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct DocumentRecord {
    pub id: String,
    pub organization_id: String,
    pub document_type: String,
    pub original_name: String,
    pub storage_path: String,
    pub sha256: String,
    pub mime_type: Option<String>,
    pub size_bytes: i64,
    pub created_by: String,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BackupRecord {
    pub id: String,
    pub organization_id: String,
    pub backup_path: String,
    pub sha256: String,
    pub encrypted: bool,
    pub app_version: String,
    pub schema_version: i64,
    pub status: String,
    pub created_by: String,
}
