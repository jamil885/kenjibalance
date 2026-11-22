use std::{collections::{HashMap, HashSet}, path::PathBuf};

use ledgeria_importing_domain::{AccountingImportSourceType, NormalizedAccountingImportRow};
use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
use serde::{Deserialize, Serialize};

use crate::open_configured;

#[derive(Debug, Clone)]
pub struct SqliteAccountingImportRepository { path: PathBuf }

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct StageAccountingImportCommand {
    pub organization_id: String,
    pub created_by: String,
    pub source_type: AccountingImportSourceType,
    pub file_name: String,
    pub source_file_hash: String,
    pub source_format: String,
    pub sheet_name: Option<String>,
    pub mapping_json: String,
    pub rows: Vec<NormalizedAccountingImportRow>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingImportBatch {
    pub id: String,
    pub organization_id: String,
    pub source_type: String,
    pub file_name: String,
    pub source_file_hash: String,
    pub status: String,
    pub total_rows: i64,
    pub valid_rows: i64,
    pub invalid_rows: i64,
    pub duplicate_rows: i64,
    pub created_at: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingImportStagedRow {
    pub id: String,
    pub source_row_number: i64,
    pub raw_json: String,
    pub normalized_json: String,
    pub fingerprint: Option<String>,
    pub validation_status: String,
    pub validation_message: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingImportStaging {
    pub batch: AccountingImportBatch,
    pub rows: Vec<AccountingImportStagedRow>,
}

impl SqliteAccountingImportRepository {
    pub fn new(path: PathBuf) -> Self { Self { path } }

    fn connection(&self) -> Result<Connection, String> {
        open_configured(&self.path).map_err(|error| error.to_string())
    }

    pub fn stage(&self, command: StageAccountingImportCommand) -> Result<AccountingImportStaging, String> {
        if command.source_file_hash.len() != 64 || !command.source_file_hash.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err("hash SHA-256 del archivo inválido".to_owned());
        }
        if command.rows.is_empty() { return Err("el archivo no contiene filas para importar".to_owned()); }
        let mut connection = self.connection()?;
        let transaction = connection.transaction_with_behavior(TransactionBehavior::Immediate).map_err(db_error)?;
        let member: bool = transaction.query_row(
            "SELECT EXISTS(SELECT 1 FROM organization_members WHERE organization_id=?1 AND user_id=?2)",
            params![command.organization_id, command.created_by], |row| row.get(0)
        ).map_err(db_error)?;
        if !member { return Err("el usuario no pertenece a la organización indicada".to_owned()); }
        let existing: Option<String> = transaction.query_row(
            "SELECT id FROM accounting_import_batches WHERE organization_id=?1 AND source_type=?2 AND source_sha256=?3",
            params![command.organization_id, command.source_type.as_str(), command.source_file_hash],
            |row| row.get(0)
        ).optional().map_err(db_error)?;
        if existing.is_some() { return Err("este archivo ya fue importado o preparado para esta organización y tipo de documento".to_owned()); }

        let mut row_states = command.rows;
        validate_rows(&transaction, &command.organization_id, command.source_type, None, &mut row_states)?;
        let total = row_states.len() as i64;
        let valid = row_states.iter().filter(|row| row.validation_status.as_str()=="valid").count() as i64;
        let invalid = row_states.iter().filter(|row| row.validation_status.as_str()=="invalid").count() as i64;
        let duplicates = row_states.iter().filter(|row| row.validation_status.as_str()=="possible_duplicate").count() as i64;
        let batch_id: String = transaction.query_row("SELECT 'aib_' || lower(hex(randomblob(16)))", [], |row| row.get(0)).map_err(db_error)?;
        transaction.execute(
            "INSERT INTO accounting_import_batches(id,organization_id,source_type,original_name,source_sha256,source_format,sheet_name,mapping_json,status,total_rows,valid_rows,invalid_rows,duplicate_rows,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,'staged',?9,?10,?11,?12,?13)",
            params![batch_id,command.organization_id,command.source_type.as_str(),command.file_name,command.source_file_hash,command.source_format,command.sheet_name,command.mapping_json,total,valid,invalid,duplicates,command.created_by]
        ).map_err(db_error)?;
        for row in &row_states {
            let id: String = transaction.query_row("SELECT 'air_' || lower(hex(randomblob(16)))", [], |record| record.get(0)).map_err(db_error)?;
            let normalized = serde_json::to_string(row).map_err(|error| error.to_string())?;
            transaction.execute(
                "INSERT INTO accounting_import_rows(id,organization_id,batch_id,source_row_number,raw_json,normalized_json,fingerprint,validation_status,validation_message) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9)",
                params![id,command.organization_id,batch_id,row.source_row_number,row.raw_json,normalized,row.fingerprint,row.validation_status.as_str(),row.validation_message]
            ).map_err(db_error)?;
        }
        transaction.commit().map_err(db_error)?;
        self.get(&command.organization_id, &batch_id)
    }

    pub fn get(&self, organization_id: &str, batch_id: &str) -> Result<AccountingImportStaging, String> {
        let connection = self.connection()?;
        let batch = load_batch(&connection, organization_id, batch_id)?;
        let mut statement = connection.prepare(
            "SELECT id,source_row_number,raw_json,normalized_json,fingerprint,validation_status,validation_message FROM accounting_import_rows WHERE organization_id=?1 AND batch_id=?2 ORDER BY source_row_number"
        ).map_err(db_error)?;
        let rows = statement.query_map(params![organization_id,batch_id], |row| Ok(AccountingImportStagedRow {
            id: row.get(0)?, source_row_number: row.get(1)?, raw_json: row.get(2)?, normalized_json: row.get(3)?,
            fingerprint: row.get(4)?, validation_status: row.get(5)?, validation_message: row.get(6)?,
        })).map_err(db_error)?.collect::<Result<Vec<_>,_>>().map_err(db_error)?;
        Ok(AccountingImportStaging { batch, rows })
    }

    pub fn list(&self, organization_id: &str) -> Result<Vec<AccountingImportBatch>, String> {
        let connection = self.connection()?;
        let mut statement = connection.prepare(
            "SELECT id,organization_id,source_type,original_name,source_sha256,status,total_rows,valid_rows,invalid_rows,duplicate_rows,created_at FROM accounting_import_batches WHERE organization_id=?1 ORDER BY created_at DESC"
        ).map_err(db_error)?;
        let batches = statement.query_map(params![organization_id], batch_from_row).map_err(db_error)?
            .collect::<Result<Vec<_>,_>>().map_err(db_error)?;
        Ok(batches)
    }

    pub fn abort(&self, organization_id: &str, batch_id: &str) -> Result<(), String> {
        let connection = self.connection()?;
        let changed = connection.execute(
            "UPDATE accounting_import_batches SET status='aborted',updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE organization_id=?1 AND id=?2 AND status IN ('staged','validated')",
            params![organization_id,batch_id]
        ).map_err(db_error)?;
        if changed != 1 { return Err("lote inexistente o que ya no puede cancelarse".to_owned()); }
        Ok(())
    }
}

fn validate_rows(
    transaction: &rusqlite::Transaction<'_>,
    organization_id: &str,
    source: AccountingImportSourceType,
    exclude_batch_id: Option<&str>,
    rows: &mut [NormalizedAccountingImportRow],
) -> Result<(), String> {
    let mut seen = HashSet::new();
    let mut seen_account_codes = HashSet::new();
    let mut group_totals: HashMap<(String, String), (i64, i64, usize, bool)> = HashMap::new();
    for row in rows.iter_mut() {
        let mut errors = row.validation_message.clone().unwrap_or_default();
        let mut append_error = |message: &str| {
            if !errors.is_empty() { errors.push_str("; "); }
            errors.push_str(message);
        };
        let mut duplicate = false;
        if !row.fingerprint.is_empty() {
            if !seen.insert(row.fingerprint.clone()) {
                duplicate = true;
            }
            let exists_in_other_batch: bool = transaction.query_row(
                "SELECT EXISTS(SELECT 1 FROM accounting_import_rows r JOIN accounting_import_batches b ON b.id=r.batch_id WHERE b.organization_id=?1 AND r.fingerprint=?2 AND b.source_type=?3 AND b.status IN ('staged','validated','confirmed') AND (?4 IS NULL OR b.id<>?4))",
                params![organization_id,row.fingerprint,source.as_str(),exclude_batch_id], |record| record.get(0)
            ).map_err(db_error)?;
            duplicate |= exists_in_other_batch;
        }
        match source {
            AccountingImportSourceType::GeneralJournal | AccountingImportSourceType::GeneralLedger | AccountingImportSourceType::TrialBalance => {
                if let Some(code) = row.account_code.as_deref() {
                    let account: Option<(String,i64,i64)> = transaction.query_row(
                        "SELECT id,is_active,is_postable FROM accounts WHERE organization_id=?1 AND code=?2",
                        params![organization_id,code], |record| Ok((record.get(0)?,record.get(1)?,record.get(2)?))
                    ).optional().map_err(db_error)?;
                    match account {
                        Some((_,active,postable)) if active==1 && (source==AccountingImportSourceType::TrialBalance || postable==1) => {},
                        Some(_) => append_error("la cuenta está inactiva o no permite contabilización"),
                        None => append_error("la cuenta no existe en el catálogo de esta organización"),
                    }
                }
                if matches!(source, AccountingImportSourceType::GeneralJournal | AccountingImportSourceType::GeneralLedger) {
                    if let Some(date) = row.date.as_deref() {
                        let open_period: bool = transaction.query_row(
                            "SELECT EXISTS(SELECT 1 FROM accounting_periods WHERE organization_id=?1 AND starts_on<=?2 AND ends_on>=?2 AND status='open')",
                            params![organization_id,date], |record| record.get(0)
                        ).map_err(db_error)?;
                        if !open_period { append_error("la fecha no pertenece a un período contable abierto"); }
                    }
                    if row.debit_minor == Some(0) && row.credit_minor == Some(0) {
                        append_error("la línea no puede tener débito y crédito en cero");
                    }
                    if let (Some(key),Some(debit),Some(credit),Some(date)) = (row.entry_key.as_deref(),row.debit_minor,row.credit_minor,row.date.as_deref()) {
                        // An entry number may be reused on another accounting date.
                        // Keep those independent journal entries from being merged.
                        let group = group_totals.entry((key.to_owned(), date.to_owned())).or_insert((0, 0, 0, false));
                        if let Some(total) = group.0.checked_add(debit) { group.0 = total; } else { group.3 = true; }
                        if let Some(total) = group.1.checked_add(credit) { group.1 = total; } else { group.3 = true; }
                        group.2 += 1;
                    }
                }
            }
            AccountingImportSourceType::ChartOfAccounts => {
                if let Some(code) = row.account_code.as_deref() {
                    if !seen_account_codes.insert(code.to_owned()) {
                        append_error("el código de cuenta está repetido dentro del archivo");
                    }
                    let exists: bool = transaction.query_row(
                        "SELECT EXISTS(SELECT 1 FROM accounts WHERE organization_id=?1 AND code=?2)",
                        params![organization_id,code], |record| record.get(0)
                    ).map_err(db_error)?;
                    if exists { append_error("el código ya existe en el catálogo; no se sobrescribirá"); }
                }
            }
        }
        if !errors.is_empty() {
            row.validation_status = ledgeria_importing_domain::ImportRowStatus::Invalid;
            row.validation_message = Some(errors);
        } else if duplicate {
            row.validation_status = ledgeria_importing_domain::ImportRowStatus::PossibleDuplicate;
            row.validation_message = Some("movimiento duplicado en este archivo o en otro lote activo".to_owned());
        } else {
            row.validation_status = ledgeria_importing_domain::ImportRowStatus::Valid;
            row.validation_message = None;
        }
    }
    if matches!(source, AccountingImportSourceType::GeneralJournal | AccountingImportSourceType::GeneralLedger) {
        for ((key, date), (debit, credit, line_count, overflow)) in group_totals {
            let message = if overflow { Some("el importe total del asiento excede el límite permitido") }
                else if line_count < 2 { Some("el asiento debe contener al menos dos líneas") }
                else if debit <= 0 || debit != credit { Some("el asiento no está cuadrado: débitos y créditos deben ser iguales y mayores que cero") }
                else { None };
            if let Some(message) = message {
                for row in rows.iter_mut().filter(|row| {
                    row.entry_key.as_deref() == Some(key.as_str())
                        && row.date.as_deref() == Some(date.as_str())
                }) {
                    row.validation_status = ledgeria_importing_domain::ImportRowStatus::Invalid;
                    let existing = row.validation_message.get_or_insert_with(String::new);
                    if !existing.is_empty() { existing.push_str("; "); }
                    existing.push_str(message);
                }
            }
        }
    }
    Ok(())
}

fn load_batch(connection: &Connection, organization_id: &str, batch_id: &str) -> Result<AccountingImportBatch, String> {
    connection.query_row(
        "SELECT id,organization_id,source_type,original_name,source_sha256,status,total_rows,valid_rows,invalid_rows,duplicate_rows,created_at FROM accounting_import_batches WHERE organization_id=?1 AND id=?2",
        params![organization_id,batch_id], batch_from_row
    ).optional().map_err(db_error)?.ok_or_else(|| "lote de importación no encontrado".to_owned())
}

fn batch_from_row(row: &rusqlite::Row<'_>) -> rusqlite::Result<AccountingImportBatch> {
    Ok(AccountingImportBatch {
        id: row.get(0)?, organization_id: row.get(1)?, source_type: row.get(2)?, file_name: row.get(3)?,
        source_file_hash: row.get(4)?, status: row.get(5)?, total_rows: row.get(6)?, valid_rows: row.get(7)?,
        invalid_rows: row.get(8)?, duplicate_rows: row.get(9)?, created_at: row.get(10)?,
    })
}

fn db_error(error: rusqlite::Error) -> String { error.to_string() }
