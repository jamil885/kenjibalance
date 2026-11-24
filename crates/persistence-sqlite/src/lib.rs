mod accounting;
mod accounting_imports;
mod banking;
mod fiscal;
mod operations;
mod reliability;
mod reporting;

use std::fs;
use std::path::{Path, PathBuf};

use rusqlite::{Connection, OptionalExtension, params};
use serde::Serialize;
use thiserror::Error;

pub use accounting::SqliteAccountingRepository;
pub use accounting_imports::{
    AccountingImportBatch, AccountingImportConfirmation, AccountingImportStagedRow,
    AccountingImportStaging, SqliteAccountingImportRepository, StageAccountingImportCommand,
};
pub use banking::SqliteBankingRepository;
pub use fiscal::SqliteFiscalRepository;
pub use operations::SqliteOperationsRepository;
pub use reliability::SqliteReliabilityRepository;
pub use reporting::SqliteReportingRepository;

const FOUNDATION_MIGRATION: &str = include_str!("../../../database/migrations/0001_foundation.sql");
const ACCOUNTING_MIGRATION: &str =
    include_str!("../../../database/migrations/0002_accounting_engine.sql");
const OPERATIONS_MIGRATION: &str = include_str!("../../../database/migrations/0003_operations.sql");
const BANKING_MIGRATION: &str = include_str!("../../../database/migrations/0004_banking.sql");
const REPORTING_MIGRATION: &str = include_str!("../../../database/migrations/0005_reporting.sql");
const FISCAL_MIGRATION: &str = include_str!("../../../database/migrations/0006_fiscal_panama.sql");
const RELIABILITY_MIGRATION: &str =
    include_str!("../../../database/migrations/0007_security_reliability.sql");
const ACCOUNTING_IMPORT_MIGRATION: &str =
    include_str!("../../../database/migrations/0008_accounting_imports.sql");
const ACCOUNTING_IMPORT_AUDIT_MIGRATION: &str =
    include_str!("../../../database/migrations/0009_accounting_import_audit_guards.sql");
const ACCOUNTING_IMPORT_REVERSAL_MIGRATION: &str =
    include_str!("../../../database/migrations/0010_accounting_import_reversal.sql");

#[derive(Debug, Error)]
pub enum DatabaseError {
    #[error("error de SQLite: {0}")]
    Sqlite(#[from] rusqlite::Error),
    #[error("error de sistema de archivos: {0}")]
    Io(#[from] std::io::Error),
    #[error("el nombre legal de la organización es obligatorio")]
    EmptyOrganizationName,
}

struct Migration {
    version: i64,
    name: &'static str,
    sql: &'static str,
}

const MIGRATIONS: &[Migration] = &[
    Migration {
        version: 1,
        name: "foundation",
        sql: FOUNDATION_MIGRATION,
    },
    Migration {
        version: 2,
        name: "accounting_engine",
        sql: ACCOUNTING_MIGRATION,
    },
    Migration {
        version: 3,
        name: "operations",
        sql: OPERATIONS_MIGRATION,
    },
    Migration {
        version: 4,
        name: "banking",
        sql: BANKING_MIGRATION,
    },
    Migration {
        version: 5,
        name: "reporting",
        sql: REPORTING_MIGRATION,
    },
    Migration {
        version: 6,
        name: "fiscal_panama",
        sql: FISCAL_MIGRATION,
    },
    Migration {
        version: 7,
        name: "security_reliability",
        sql: RELIABILITY_MIGRATION,
    },
    Migration {
        version: 8,
        name: "accounting_imports",
        sql: ACCOUNTING_IMPORT_MIGRATION,
    },
    Migration {
        version: 9,
        name: "accounting_import_audit_guards",
        sql: ACCOUNTING_IMPORT_AUDIT_MIGRATION,
    },
    Migration {
        version: 10,
        name: "accounting_import_reversal",
        sql: ACCOUNTING_IMPORT_REVERSAL_MIGRATION,
    },
];

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct LocalWorkspace {
    pub user_id: String,
    pub organization_id: String,
    pub organization_name: String,
    pub base_currency: String,
}

pub struct Database {
    connection: Connection,
    path: PathBuf,
}

impl Database {
    pub fn initialize(path: &Path) -> Result<(), DatabaseError> {
        Self::open(path).map(|_| ())
    }

    pub fn open(path: &Path) -> Result<Self, DatabaseError> {
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent)?;
        }

        let mut connection = Connection::open(path)?;
        configure_connection(&connection)?;
        apply_migrations(&mut connection)?;

        Ok(Self {
            connection,
            path: path.to_path_buf(),
        })
    }

    pub fn schema_version(&self) -> Result<i64, DatabaseError> {
        let version = self.connection.query_row(
            "SELECT COALESCE(MAX(version), 0) FROM schema_migrations",
            [],
            |row| row.get(0),
        )?;
        Ok(version)
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    pub fn accounting_repository(&self) -> SqliteAccountingRepository {
        SqliteAccountingRepository::new(self.path.clone())
    }

    pub fn operations_repository(&self) -> SqliteOperationsRepository {
        SqliteOperationsRepository::new(self.path.clone())
    }

    pub fn banking_repository(&self) -> SqliteBankingRepository {
        SqliteBankingRepository::new(self.path.clone())
    }

    pub fn local_workspace(&self) -> Result<Option<LocalWorkspace>, DatabaseError> {
        let workspace = self
            .connection
            .query_row(
                "SELECT u.id, o.id, o.legal_name, o.base_currency\n\
               FROM organization_members m\n\
               JOIN users u ON u.id = m.user_id\n\
               JOIN organizations o ON o.id = m.organization_id\n\
              WHERE u.is_active = 1\n\
              ORDER BY m.created_at, o.created_at\n\
              LIMIT 1",
                [],
                |row| {
                    Ok(LocalWorkspace {
                        user_id: row.get(0)?,
                        organization_id: row.get(1)?,
                        organization_name: row.get(2)?,
                        base_currency: row.get(3)?,
                    })
                },
            )
            .optional()?;
        Ok(workspace)
    }

    pub fn create_local_workspace(
        &mut self,
        legal_name: &str,
    ) -> Result<LocalWorkspace, DatabaseError> {
        let legal_name = legal_name.trim();
        if legal_name.is_empty() {
            return Err(DatabaseError::EmptyOrganizationName);
        }
        if let Some(existing) = self.local_workspace()? {
            return Ok(existing);
        }

        let transaction = self.connection.transaction()?;
        let user_id: String =
            transaction.query_row("SELECT 'usr_' || lower(hex(randomblob(16)))", [], |row| {
                row.get(0)
            })?;
        let organization_id: String =
            transaction.query_row("SELECT 'org_' || lower(hex(randomblob(16)))", [], |row| {
                row.get(0)
            })?;

        transaction.execute(
            "INSERT INTO users(id, display_name) VALUES (?1, 'Usuario local')",
            params![user_id],
        )?;
        transaction.execute(
            "INSERT INTO organizations(id, legal_name, country_code, base_currency, timezone)\n\
             VALUES (?1, ?2, 'PA', 'USD', 'America/Panama')",
            params![organization_id, legal_name],
        )?;
        transaction.execute(
            "INSERT INTO organization_members(organization_id, user_id, role) VALUES (?1, ?2, 'owner')",
            params![organization_id, user_id],
        )?;
        transaction.commit()?;

        Ok(LocalWorkspace {
            user_id,
            organization_id,
            organization_name: legal_name.to_owned(),
            base_currency: "USD".to_owned(),
        })
    }
}

pub(crate) fn open_configured(path: &Path) -> Result<Connection, rusqlite::Error> {
    let connection = Connection::open(path)?;
    configure_connection(&connection)?;
    Ok(connection)
}

fn configure_connection(connection: &Connection) -> Result<(), rusqlite::Error> {
    connection.execute_batch(
        "PRAGMA foreign_keys = ON;\n\
         PRAGMA journal_mode = WAL;\n\
         PRAGMA synchronous = FULL;\n\
         PRAGMA busy_timeout = 5000;",
    )?;
    Ok(())
}

fn apply_migrations(connection: &mut Connection) -> Result<(), DatabaseError> {
    connection.execute_batch(
        "CREATE TABLE IF NOT EXISTS schema_migrations (\n\
             version INTEGER PRIMARY KEY,\n\
             name TEXT NOT NULL,\n\
             applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))\n\
         );",
    )?;

    for migration in MIGRATIONS {
        let applied = connection
            .query_row(
                "SELECT version FROM schema_migrations WHERE version = ?1",
                params![migration.version],
                |row| row.get::<_, i64>(0),
            )
            .optional()?;

        if applied.is_some() {
            continue;
        }

        let transaction = connection.transaction()?;
        transaction.execute_batch(migration.sql)?;
        transaction.execute(
            "INSERT INTO schema_migrations(version, name) VALUES (?1, ?2)",
            params![migration.version, migration.name],
        )?;
        transaction.commit()?;
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::{apply_migrations, configure_connection};
    use rusqlite::Connection;

    #[test]
    fn migrations_are_idempotent() {
        let mut connection = Connection::open_in_memory().expect("open database");
        configure_connection(&connection).expect("configure");

        apply_migrations(&mut connection).expect("first migration pass");
        apply_migrations(&mut connection).expect("second migration pass");

        let count: i64 = connection
            .query_row("SELECT COUNT(*) FROM schema_migrations", [], |row| {
                row.get(0)
            })
            .expect("count migrations");
        assert_eq!(count, 10);
    }
}
