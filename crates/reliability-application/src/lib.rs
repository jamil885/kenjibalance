use argon2::{
    Argon2,
    password_hash::{
        PasswordHash, PasswordHasher, PasswordVerifier, SaltString,
        rand_core::OsRng as PasswordOsRng,
    },
};
use chacha20poly1305::{
    KeyInit, XChaCha20Poly1305, XNonce,
    aead::{Aead, OsRng, rand_core::RngCore},
};
use ledgeria_reliability_domain::{AuditEvent, BackupRecord, DocumentRecord};
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::Cursor,
    path::{Path, PathBuf},
};
use thiserror::Error;
#[derive(Debug, Error)]
pub enum ReliabilityError {
    #[error("io: {0}")]
    Io(#[from] std::io::Error),
    #[error("repository: {0}")]
    Repository(String),
    #[error("contraseña de backup debe tener al menos 10 caracteres")]
    WeakPassphrase,
    #[error("backup cifrado inválido")]
    InvalidBackup,
    #[error("crypto failure")]
    Crypto,
}
pub trait ReliabilityRepository {
    fn new_id(&self, prefix: &str) -> Result<String, String>;
    fn schema_version(&self) -> Result<i64, String>;
    fn list_audit(&self, organization_id: &str, limit: i64) -> Result<Vec<AuditEvent>, String>;
    fn find_document_by_hash(
        &self,
        organization_id: &str,
        sha256: &str,
    ) -> Result<Option<DocumentRecord>, String>;
    fn save_document(&self, doc: &DocumentRecord) -> Result<(), String>;
    fn list_documents(&self, organization_id: &str) -> Result<Vec<DocumentRecord>, String>;
    fn link_document(
        &self,
        link_id: &str,
        organization_id: &str,
        document_id: &str,
        target_kind: &str,
        target_id: &str,
    ) -> Result<(), String>;
    fn save_backup(&self, b: &BackupRecord) -> Result<(), String>;
    fn checkpoint(&self) -> Result<(), String>;
    fn validate_database_file(&self, path: &Path) -> Result<(), String>;
    fn database_path(&self) -> PathBuf;
    fn save_password_hash(&self, user_id: &str, password_hash: &str) -> Result<(), String>;
    fn password_hash(&self, user_id: &str) -> Result<Option<String>, String>;
}
pub struct ReliabilityService<R> {
    repo: R,
    document_root: PathBuf,
}
impl<R: ReliabilityRepository> ReliabilityService<R> {
    pub fn new(repo: R, document_root: PathBuf) -> Self {
        Self {
            repo,
            document_root,
        }
    }
    pub fn list_audit(&self, org: &str, limit: i64) -> Result<Vec<AuditEvent>, ReliabilityError> {
        self.repo
            .list_audit(org, limit)
            .map_err(ReliabilityError::Repository)
    }
    pub fn set_local_password(
        &self,
        user_id: &str,
        password: &str,
    ) -> Result<(), ReliabilityError> {
        if password.chars().count() < 10 {
            return Err(ReliabilityError::WeakPassphrase);
        }
        let salt = SaltString::generate(&mut PasswordOsRng);
        let hash = Argon2::default()
            .hash_password(password.as_bytes(), &salt)
            .map_err(|_| ReliabilityError::Crypto)?
            .to_string();
        self.repo
            .save_password_hash(user_id, &hash)
            .map_err(ReliabilityError::Repository)
    }
    pub fn verify_local_password(
        &self,
        user_id: &str,
        password: &str,
    ) -> Result<bool, ReliabilityError> {
        let Some(encoded) = self
            .repo
            .password_hash(user_id)
            .map_err(ReliabilityError::Repository)?
        else {
            return Ok(false);
        };
        let parsed = PasswordHash::new(&encoded).map_err(|_| ReliabilityError::Crypto)?;
        Ok(Argon2::default()
            .verify_password(password.as_bytes(), &parsed)
            .is_ok())
    }
    pub fn has_local_password(&self, user_id: &str) -> Result<bool, ReliabilityError> {
        Ok(self
            .repo
            .password_hash(user_id)
            .map_err(ReliabilityError::Repository)?
            .is_some())
    }
    pub fn list_documents(&self, org: &str) -> Result<Vec<DocumentRecord>, ReliabilityError> {
        self.repo
            .list_documents(org)
            .map_err(ReliabilityError::Repository)
    }
    pub fn link_document(
        &self,
        org: &str,
        document_id: &str,
        target_kind: &str,
        target_id: &str,
    ) -> Result<(), ReliabilityError> {
        let id = self
            .repo
            .new_id("dln")
            .map_err(ReliabilityError::Repository)?;
        self.repo
            .link_document(&id, org, document_id, target_kind, target_id)
            .map_err(ReliabilityError::Repository)
    }
    pub fn register_document(
        &self,
        org: &str,
        user: &str,
        document_type: &str,
        source: &Path,
    ) -> Result<DocumentRecord, ReliabilityError> {
        let bytes = fs::read(source)?;
        let hash = hex(&Sha256::digest(&bytes));
        if let Some(existing) = self
            .repo
            .find_document_by_hash(org, &hash)
            .map_err(ReliabilityError::Repository)?
        {
            return Ok(existing);
        }
        let id = self
            .repo
            .new_id("doc")
            .map_err(ReliabilityError::Repository)?;
        let ext = source.extension().and_then(|x| x.to_str()).unwrap_or("bin");
        let dir = self.document_root.join(org).join(&hash[0..2]);
        fs::create_dir_all(&dir)?;
        let target = dir.join(format!("{}.{}", hash, ext));
        fs::write(&target, &bytes)?;
        let doc = DocumentRecord {
            id,
            organization_id: org.into(),
            document_type: document_type.into(),
            original_name: source
                .file_name()
                .and_then(|x| x.to_str())
                .unwrap_or("documento")
                .into(),
            storage_path: target.to_string_lossy().into_owned(),
            sha256: hash,
            mime_type: None,
            size_bytes: bytes.len() as i64,
            created_by: user.into(),
        };
        self.repo
            .save_document(&doc)
            .map_err(ReliabilityError::Repository)?;
        Ok(doc)
    }
    pub fn create_backup(
        &self,
        org: &str,
        user: &str,
        destination: &Path,
        passphrase: &str,
        app_version: &str,
    ) -> Result<BackupRecord, ReliabilityError> {
        if passphrase.chars().count() < 10 {
            return Err(ReliabilityError::WeakPassphrase);
        }
        self.repo
            .checkpoint()
            .map_err(ReliabilityError::Repository)?;
        let mut tar_bytes = vec![];
        {
            let mut tar = tar::Builder::new(&mut tar_bytes);
            tar.append_path_with_name(self.repo.database_path(), "database/kenjibalance.sqlite3")?;
            if self.document_root.exists() {
                tar.append_dir_all("documents", &self.document_root)?;
            }
            tar.finish()?;
        }
        let encrypted = encrypt(&tar_bytes, passphrase)?;
        fs::write(destination, &encrypted)?;
        let hash = hex(&Sha256::digest(&encrypted));
        let rec = BackupRecord {
            id: self
                .repo
                .new_id("bak")
                .map_err(ReliabilityError::Repository)?,
            organization_id: org.into(),
            backup_path: destination.to_string_lossy().into_owned(),
            sha256: hash,
            encrypted: true,
            app_version: app_version.into(),
            schema_version: self
                .repo
                .schema_version()
                .map_err(ReliabilityError::Repository)?,
            status: "verified".into(),
            created_by: user.into(),
        };
        self.repo
            .save_backup(&rec)
            .map_err(ReliabilityError::Repository)?;
        Ok(rec)
    }
    pub fn verify_backup(path: &Path, passphrase: &str) -> Result<(), ReliabilityError> {
        let data = fs::read(path)?;
        let plain = decrypt(&data, passphrase)?;
        let mut ar = tar::Archive::new(Cursor::new(plain));
        for item in ar.entries()? {
            item?;
        }
        Ok(())
    }
    pub fn restore_backup(&self, path: &Path, passphrase: &str) -> Result<(), ReliabilityError> {
        let data = fs::read(path)?;
        let plain = decrypt(&data, passphrase)?;
        let base = self
            .repo
            .database_path()
            .parent()
            .unwrap_or(Path::new("."))
            .to_path_buf();
        let staging = base.join("restore-staging");
        if staging.exists() {
            fs::remove_dir_all(&staging)?;
        }
        fs::create_dir_all(&staging)?;
        tar::Archive::new(Cursor::new(plain)).unpack(&staging)?;
        let candidate_new = staging.join("database/kenjibalance.sqlite3");
        let candidate_legacy = staging.join("database/ledgeria.sqlite3");
        let candidate = if candidate_new.is_file() {
            candidate_new
        } else if candidate_legacy.is_file() {
            candidate_legacy
        } else {
            return Err(ReliabilityError::InvalidBackup);
        };
        self.repo
            .validate_database_file(&candidate)
            .map_err(|_| ReliabilityError::InvalidBackup)?;
        self.repo
            .checkpoint()
            .map_err(ReliabilityError::Repository)?;
        let active = self.repo.database_path();
        let safety = active.with_extension("pre-restore.sqlite3");
        fs::copy(&active, &safety)?;
        remove_sqlite_sidecars(&active)?;
        fs::copy(&candidate, &active)?;
        self.repo
            .validate_database_file(&active)
            .map_err(ReliabilityError::Repository)?;
        let docs = staging.join("documents");
        if docs.exists() {
            copy_tree(&docs, &self.document_root)?;
        }
        fs::remove_dir_all(&staging)?;
        Ok(())
    }
}
fn encrypt(data: &[u8], pass: &str) -> Result<Vec<u8>, ReliabilityError> {
    let mut salt = [0u8; 16];
    let mut nonce = [0u8; 24];
    let mut rng = OsRng;
    rng.fill_bytes(&mut salt);
    rng.fill_bytes(&mut nonce);
    let mut key = [0u8; 32];
    Argon2::default()
        .hash_password_into(pass.as_bytes(), &salt, &mut key)
        .map_err(|_| ReliabilityError::Crypto)?;
    let cipher = XChaCha20Poly1305::new((&key).into());
    let ct = cipher
        .encrypt(XNonce::from_slice(&nonce), data)
        .map_err(|_| ReliabilityError::Crypto)?;
    let mut out = b"LDGBACKUP1".to_vec();
    out.extend_from_slice(&salt);
    out.extend_from_slice(&nonce);
    out.extend_from_slice(&ct);
    Ok(out)
}
fn decrypt(data: &[u8], pass: &str) -> Result<Vec<u8>, ReliabilityError> {
    if data.len() < 50 || &data[..10] != b"LDGBACKUP1" {
        return Err(ReliabilityError::InvalidBackup);
    }
    let salt = &data[10..26];
    let nonce = &data[26..50];
    let mut key = [0u8; 32];
    Argon2::default()
        .hash_password_into(pass.as_bytes(), salt, &mut key)
        .map_err(|_| ReliabilityError::Crypto)?;
    XChaCha20Poly1305::new((&key).into())
        .decrypt(XNonce::from_slice(nonce), &data[50..])
        .map_err(|_| ReliabilityError::InvalidBackup)
}
fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn copy_tree(src: &Path, dst: &Path) -> Result<(), std::io::Error> {
    fs::create_dir_all(dst)?;
    for e in fs::read_dir(src)? {
        let e = e?;
        let target = dst.join(e.file_name());
        if e.file_type()?.is_dir() {
            copy_tree(&e.path(), &target)?
        } else {
            fs::copy(e.path(), target)?;
        }
    }
    Ok(())
}

fn remove_sqlite_sidecars(database: &Path) -> Result<(), std::io::Error> {
    let raw = database.to_string_lossy();
    for suffix in ["-wal", "-shm"] {
        let sidecar = PathBuf::from(format!("{raw}{suffix}"));
        if sidecar.exists() {
            fs::remove_file(sidecar)?;
        }
    }
    Ok(())
}
