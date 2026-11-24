use std::{
    collections::{HashMap, HashSet},
    path::PathBuf,
};

use ledgeria_accounting_domain::{
    Account, AccountType, AccountingDate, AccountingPeriod, EntryKind, EntryStatus, JournalEntry,
    JournalEntryLine, NormalBalance, PeriodStatus,
};
use ledgeria_importing_domain::{AccountingImportSourceType, NormalizedAccountingImportRow};
use rusqlite::{Connection, OptionalExtension, TransactionBehavior, params};
use serde::{Deserialize, Serialize};

use crate::{
    accounting::{insert_entry_draft, insert_lines},
    open_configured,
};

#[derive(Debug)]
struct RawAccountRecord {
    id: String,
    organization_id: String,
    code: String,
    name: String,
    parent_account_id: Option<String>,
    account_type: String,
    normal_balance: String,
    is_postable: i64,
    is_active: i64,
}

#[derive(Debug, Clone)]
pub struct SqliteAccountingImportRepository {
    path: PathBuf,
}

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

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingImportConfirmation {
    pub batch: AccountingImportBatch,
    pub created_account_ids: Vec<String>,
    pub created_journal_entry_ids: Vec<String>,
}

impl SqliteAccountingImportRepository {
    pub fn new(path: PathBuf) -> Self {
        Self { path }
    }

    fn connection(&self) -> Result<Connection, String> {
        open_configured(&self.path).map_err(|error| error.to_string())
    }

    pub fn stage(
        &self,
        command: StageAccountingImportCommand,
    ) -> Result<AccountingImportStaging, String> {
        if command.source_file_hash.len() != 64
            || !command
                .source_file_hash
                .bytes()
                .all(|b| b.is_ascii_hexdigit())
        {
            return Err("hash SHA-256 del archivo inválido".to_owned());
        }
        if command.rows.is_empty() {
            return Err("el archivo no contiene filas para importar".to_owned());
        }
        let mut connection = self.connection()?;
        let transaction = connection
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(db_error)?;
        let member: bool = transaction.query_row(
            "SELECT EXISTS(SELECT 1 FROM organization_members WHERE organization_id=?1 AND user_id=?2)",
            params![command.organization_id, command.created_by], |row| row.get(0)
        ).map_err(db_error)?;
        if !member {
            return Err("el usuario no pertenece a la organización indicada".to_owned());
        }
        let existing: Option<String> = transaction.query_row(
            "SELECT id FROM accounting_import_batches WHERE organization_id=?1 AND source_type=?2 AND source_sha256=?3",
            params![command.organization_id, command.source_type.as_str(), command.source_file_hash],
            |row| row.get(0)
        ).optional().map_err(db_error)?;
        if existing.is_some() {
            return Err("este archivo ya fue importado o preparado para esta organización y tipo de documento".to_owned());
        }

        let mut row_states = command.rows;
        validate_rows(
            &transaction,
            &command.organization_id,
            command.source_type,
            None,
            &mut row_states,
        )?;
        let total = row_states.len() as i64;
        let valid = row_states
            .iter()
            .filter(|row| row.validation_status.as_str() == "valid")
            .count() as i64;
        let invalid = row_states
            .iter()
            .filter(|row| row.validation_status.as_str() == "invalid")
            .count() as i64;
        let duplicates = row_states
            .iter()
            .filter(|row| row.validation_status.as_str() == "possible_duplicate")
            .count() as i64;
        let batch_id: String = transaction
            .query_row("SELECT 'aib_' || lower(hex(randomblob(16)))", [], |row| {
                row.get(0)
            })
            .map_err(db_error)?;
        transaction.execute(
            "INSERT INTO accounting_import_batches(id,organization_id,source_type,original_name,source_sha256,source_format,sheet_name,mapping_json,status,total_rows,valid_rows,invalid_rows,duplicate_rows,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,'staged',?9,?10,?11,?12,?13)",
            params![batch_id,command.organization_id,command.source_type.as_str(),command.file_name,command.source_file_hash,command.source_format,command.sheet_name,command.mapping_json,total,valid,invalid,duplicates,command.created_by]
        ).map_err(db_error)?;
        for row in &row_states {
            let id: String = transaction
                .query_row(
                    "SELECT 'air_' || lower(hex(randomblob(16)))",
                    [],
                    |record| record.get(0),
                )
                .map_err(db_error)?;
            let normalized = serde_json::to_string(row).map_err(|error| error.to_string())?;
            transaction.execute(
                "INSERT INTO accounting_import_rows(id,organization_id,batch_id,source_row_number,raw_json,normalized_json,fingerprint,validation_status,validation_message) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9)",
                params![id,command.organization_id,batch_id,row.source_row_number,row.raw_json,normalized,row.fingerprint,row.validation_status.as_str(),row.validation_message]
            ).map_err(db_error)?;
        }
        transaction.commit().map_err(db_error)?;
        self.get(&command.organization_id, &batch_id, &command.created_by)
    }

    pub fn get(
        &self,
        organization_id: &str,
        batch_id: &str,
        requested_by: &str,
    ) -> Result<AccountingImportStaging, String> {
        let connection = self.connection()?;
        let member: bool = connection.query_row(
            "SELECT EXISTS(SELECT 1 FROM organization_members WHERE organization_id=?1 AND user_id=?2)",
            params![organization_id, requested_by], |row| row.get(0)
        ).map_err(db_error)?;
        if !member {
            return Err("el usuario no pertenece a la organización indicada".to_owned());
        }
        let batch = load_batch(&connection, organization_id, batch_id)?;
        let mut statement = connection.prepare(
            "SELECT id,source_row_number,raw_json,normalized_json,fingerprint,validation_status,validation_message FROM accounting_import_rows WHERE organization_id=?1 AND batch_id=?2 ORDER BY source_row_number"
        ).map_err(db_error)?;
        let rows = statement
            .query_map(params![organization_id, batch_id], |row| {
                Ok(AccountingImportStagedRow {
                    id: row.get(0)?,
                    source_row_number: row.get(1)?,
                    raw_json: row.get(2)?,
                    normalized_json: row.get(3)?,
                    fingerprint: row.get(4)?,
                    validation_status: row.get(5)?,
                    validation_message: row.get(6)?,
                })
            })
            .map_err(db_error)?
            .collect::<Result<Vec<_>, _>>()
            .map_err(db_error)?;
        Ok(AccountingImportStaging { batch, rows })
    }

    pub fn list(
        &self,
        organization_id: &str,
        requested_by: &str,
    ) -> Result<Vec<AccountingImportBatch>, String> {
        let connection = self.connection()?;
        let member: bool = connection.query_row(
            "SELECT EXISTS(SELECT 1 FROM organization_members WHERE organization_id=?1 AND user_id=?2)",
            params![organization_id, requested_by], |row| row.get(0)
        ).map_err(db_error)?;
        if !member {
            return Err("el usuario no pertenece a la organización indicada".to_owned());
        }
        let mut statement = connection.prepare(
            "SELECT id,organization_id,source_type,original_name,source_sha256,status,total_rows,valid_rows,invalid_rows,duplicate_rows,created_at FROM accounting_import_batches WHERE organization_id=?1 ORDER BY created_at DESC"
        ).map_err(db_error)?;
        let batches = statement
            .query_map(params![organization_id], batch_from_row)
            .map_err(db_error)?
            .collect::<Result<Vec<_>, _>>()
            .map_err(db_error)?;
        Ok(batches)
    }

    /// Confirms a staged accounting import atomically. Journal entries are always
    /// created as drafts; this operation never posts to the ledger.
    pub fn confirm(
        &self,
        organization_id: &str,
        batch_id: &str,
        confirmed_by: &str,
    ) -> Result<AccountingImportConfirmation, String> {
        let mut connection = self.connection()?;
        let transaction = connection
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(db_error)?;

        let member: bool = transaction.query_row(
            "SELECT EXISTS(SELECT 1 FROM organization_members WHERE organization_id=?1 AND user_id=?2)",
            params![organization_id, confirmed_by], |row| row.get(0)
        ).map_err(db_error)?;
        if !member {
            return Err("el usuario no pertenece a la organización indicada".to_owned());
        }

        let (source_type, status): (String, String) = transaction.query_row(
            "SELECT source_type,status FROM accounting_import_batches WHERE organization_id=?1 AND id=?2",
            params![organization_id, batch_id],
            |row| Ok((row.get(0)?, row.get(1)?))
        ).optional().map_err(db_error)?
            .ok_or_else(|| "lote de importación no encontrado".to_owned())?;
        if status != "staged" && status != "validated" {
            return Err("el lote ya fue confirmado, cancelado o no admite confirmación".to_owned());
        }
        let source = match source_type.as_str() {
            "general_journal" => AccountingImportSourceType::GeneralJournal,
            "general_ledger" => AccountingImportSourceType::GeneralLedger,
            "trial_balance" => AccountingImportSourceType::TrialBalance,
            "chart_of_accounts" => AccountingImportSourceType::ChartOfAccounts,
            _ => return Err("tipo de importación contable desconocido".to_owned()),
        };

        let mut statement = transaction.prepare(
            "SELECT id,normalized_json,validation_status FROM accounting_import_rows WHERE organization_id=?1 AND batch_id=?2 ORDER BY source_row_number"
        ).map_err(db_error)?;
        let stored_rows = statement
            .query_map(params![organization_id, batch_id], |row| {
                Ok((
                    row.get::<_, String>(0)?,
                    row.get::<_, String>(1)?,
                    row.get::<_, String>(2)?,
                ))
            })
            .map_err(db_error)?
            .collect::<Result<Vec<_>, _>>()
            .map_err(db_error)?;
        drop(statement);
        if stored_rows.is_empty() {
            return Err("el lote no contiene filas para confirmar".to_owned());
        }

        let mut rows = Vec::with_capacity(stored_rows.len());
        for (_, json, old_status) in &stored_rows {
            let mut row: NormalizedAccountingImportRow = serde_json::from_str(json)
                .map_err(|error| format!("fila normalizada ilegible: {error}"))?;
            // Possible-duplicate is a database validation result, not a source-file
            // parsing error. Recalculate it against current batches below.
            if old_status == "possible_duplicate" {
                row.validation_message = None;
            }
            rows.push(row);
        }
        validate_rows(
            &transaction,
            organization_id,
            source,
            Some(batch_id),
            &mut rows,
        )?;

        let valid = rows
            .iter()
            .filter(|row| row.validation_status.as_str() == "valid")
            .count() as i64;
        let invalid = rows
            .iter()
            .filter(|row| row.validation_status.as_str() == "invalid")
            .count() as i64;
        let duplicates = rows
            .iter()
            .filter(|row| row.validation_status.as_str() == "possible_duplicate")
            .count() as i64;
        for ((row_id, _, _), row) in stored_rows.iter().zip(rows.iter()) {
            let normalized = serde_json::to_string(row).map_err(|error| error.to_string())?;
            transaction.execute(
                "UPDATE accounting_import_rows SET normalized_json=?1,validation_status=?2,validation_message=?3 WHERE organization_id=?4 AND batch_id=?5 AND id=?6",
                params![normalized,row.validation_status.as_str(),row.validation_message,organization_id,batch_id,row_id]
            ).map_err(db_error)?;
        }
        transaction.execute(
            "UPDATE accounting_import_batches SET valid_rows=?1,invalid_rows=?2,duplicate_rows=?3,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE organization_id=?4 AND id=?5",
            params![valid,invalid,duplicates,organization_id,batch_id]
        ).map_err(db_error)?;

        if invalid > 0 || duplicates > 0 {
            transaction.commit().map_err(db_error)?;
            return Err(format!(
                "el lote requiere correcciones: {invalid} filas inválidas y {duplicates} posibles duplicados"
            ));
        }

        let mut created_account_ids = Vec::new();
        let mut created_journal_entry_ids = Vec::new();
        match source {
            AccountingImportSourceType::ChartOfAccounts => {
                for row in &rows {
                    let account = Account {
                        id: random_id(&transaction, "acc")?,
                        organization_id: organization_id.to_owned(),
                        code: row
                            .account_code
                            .clone()
                            .ok_or_else(|| "fila sin código de cuenta".to_owned())?,
                        name: row
                            .account_name
                            .clone()
                            .ok_or_else(|| "fila sin nombre de cuenta".to_owned())?,
                        parent_account_id: None,
                        account_type: row
                            .account_type
                            .ok_or_else(|| "fila sin tipo de cuenta".to_owned())?,
                        normal_balance: row
                            .normal_balance
                            .ok_or_else(|| "fila sin naturaleza contable".to_owned())?,
                        is_postable: true,
                        is_active: true,
                    };
                    account.validate().map_err(|error| error.to_string())?;
                    transaction.execute(
                        "INSERT INTO accounts(id,organization_id,code,name,parent_account_id,account_type,normal_balance,is_postable,is_active) VALUES (?1,?2,?3,?4,NULL,?5,?6,1,1)",
                        params![account.id,account.organization_id,account.code.trim(),account.name.trim(),account.account_type.as_str(),account.normal_balance.as_str()]
                    ).map_err(db_error)?;
                    insert_import_artifact(
                        &transaction,
                        organization_id,
                        batch_id,
                        "account",
                        &account.id,
                    )?;
                    created_account_ids.push(account.id);
                }
            }
            AccountingImportSourceType::GeneralJournal
            | AccountingImportSourceType::GeneralLedger => {
                let base_currency: String = transaction
                    .query_row(
                        "SELECT base_currency FROM organizations WHERE id=?1",
                        params![organization_id],
                        |row| row.get(0),
                    )
                    .map_err(db_error)?;
                let mut groups: std::collections::BTreeMap<
                    (String, String),
                    Vec<NormalizedAccountingImportRow>,
                > = std::collections::BTreeMap::new();
                for row in rows {
                    let key = row
                        .entry_key
                        .clone()
                        .ok_or_else(|| "fila sin identificador de asiento".to_owned())?;
                    let date = row
                        .date
                        .clone()
                        .ok_or_else(|| "fila sin fecha".to_owned())?;
                    groups.entry((key, date)).or_default().push(row);
                }
                for ((entry_key, date_text), group) in groups {
                    let date = AccountingDate::parse(date_text.clone())
                        .map_err(|error| error.to_string())?;
                    let period_raw: Option<(String,String,String,String,String)> = transaction.query_row(
                        "SELECT id,name,starts_on,ends_on,status FROM accounting_periods WHERE organization_id=?1 AND starts_on<=?2 AND ends_on>=?2",
                        params![organization_id,date_text],
                        |row| Ok((row.get(0)?,row.get(1)?,row.get(2)?,row.get(3)?,row.get(4)?))
                    ).optional().map_err(db_error)?;
                    let (period_id, period_name, starts_on, ends_on, period_status) = period_raw
                        .ok_or_else(|| format!("no existe período contable para {date_text}"))?;
                    let period = AccountingPeriod {
                        id: period_id,
                        organization_id: organization_id.to_owned(),
                        name: period_name,
                        starts_on: AccountingDate::parse(starts_on)
                            .map_err(|error| error.to_string())?,
                        ends_on: AccountingDate::parse(ends_on)
                            .map_err(|error| error.to_string())?,
                        status: parse_period_status(&period_status)?,
                    };
                    let entry_id = random_id(&transaction, "je")?;
                    let description = group
                        .iter()
                        .find_map(|row| {
                            row.description
                                .as_deref()
                                .filter(|value| !value.trim().is_empty())
                        })
                        .map(str::trim)
                        .map(str::to_owned)
                        .unwrap_or_else(|| format!("Importación {entry_key}"));
                    let mut accounts = Vec::new();
                    let mut lines = Vec::with_capacity(group.len());
                    for row in group {
                        let code = row
                            .account_code
                            .as_deref()
                            .ok_or_else(|| "fila sin código de cuenta".to_owned())?;
                        let raw_account: Option<RawAccountRecord> = transaction.query_row(
                            "SELECT id,organization_id,code,name,parent_account_id,account_type,normal_balance,is_postable,is_active FROM accounts WHERE organization_id=?1 AND code=?2",
                            params![organization_id,code],
                            |record| Ok(RawAccountRecord {
                                id: record.get(0)?,
                                organization_id: record.get(1)?,
                                code: record.get(2)?,
                                name: record.get(3)?,
                                parent_account_id: record.get(4)?,
                                account_type: record.get(5)?,
                                normal_balance: record.get(6)?,
                                is_postable: record.get(7)?,
                                is_active: record.get(8)?,
                            })
                        ).optional().map_err(db_error)?;
                        let raw_account =
                            raw_account.ok_or_else(|| format!("la cuenta {code} ya no existe"))?;
                        let account = Account {
                            id: raw_account.id,
                            organization_id: raw_account.organization_id,
                            code: raw_account.code,
                            name: raw_account.name,
                            parent_account_id: raw_account.parent_account_id,
                            account_type: parse_account_type(&raw_account.account_type)?,
                            normal_balance: parse_normal_balance(&raw_account.normal_balance)?,
                            is_postable: raw_account.is_postable == 1,
                            is_active: raw_account.is_active == 1,
                        };
                        if !accounts
                            .iter()
                            .any(|existing: &Account| existing.id == account.id)
                        {
                            accounts.push(account.clone());
                        }
                        lines.push(JournalEntryLine {
                            id: random_id(&transaction, "jel")?,
                            account_id: account.id,
                            description: row.description,
                            debit_minor: row
                                .debit_minor
                                .ok_or_else(|| "fila sin débito".to_owned())?,
                            credit_minor: row
                                .credit_minor
                                .ok_or_else(|| "fila sin crédito".to_owned())?,
                            currency_code: base_currency.clone(),
                        });
                    }
                    let entry = JournalEntry {
                        id: entry_id,
                        organization_id: organization_id.to_owned(),
                        period_id: period.id.clone(),
                        entry_number: None,
                        date,
                        description,
                        kind: EntryKind::Ordinary,
                        status: EntryStatus::Draft,
                        base_currency: base_currency.clone(),
                        reversal_of_entry_id: None,
                        created_by: confirmed_by.to_owned(),
                        lines,
                    };
                    entry
                        .validate_for_posting(&period, &accounts)
                        .map_err(|error| error.to_string())?;
                    insert_entry_draft(&transaction, &entry).map_err(|error| error.to_string())?;
                    insert_lines(&transaction, &entry).map_err(|error| error.to_string())?;
                    insert_import_artifact(
                        &transaction,
                        organization_id,
                        batch_id,
                        "journal_entry",
                        &entry.id,
                    )?;
                    created_journal_entry_ids.push(entry.id);
                }
            }
            // Trial-balance imports are retained as confirmed audit evidence only.
            // They do not create journal entries or mutate the accounting ledger.
            AccountingImportSourceType::TrialBalance => {}
        }

        transaction.execute(
            "UPDATE accounting_import_batches SET status='validated',updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE organization_id=?1 AND id=?2 AND status='staged'",
            params![organization_id,batch_id]
        ).map_err(db_error)?;
        transaction.execute(
            "UPDATE accounting_import_batches SET status='confirmed',confirmed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE organization_id=?1 AND id=?2 AND status='validated'",
            params![organization_id,batch_id]
        ).map_err(db_error)?;
        transaction.execute(
            "INSERT INTO audit_logs(id,organization_id,actor_user_id,action,object_type,object_id,old_value_json,new_value_json,source)
             VALUES (?1,?2,?3,'confirm','accounting_import_batch',?4,'{\"status\":\"validated\"}','{\"status\":\"confirmed\"}','application')",
            params![random_id(&transaction,"aud")?,organization_id,confirmed_by,batch_id]
        ).map_err(db_error)?;
        transaction.commit().map_err(db_error)?;

        Ok(AccountingImportConfirmation {
            batch: load_batch_after_commit(self, organization_id, batch_id)?,
            created_account_ids,
            created_journal_entry_ids,
        })
    }

    /// Reverts a confirmed import atomically without deleting its audit evidence.
    /// Draft entries are removed; imported accounts are retained and deactivated.
    /// Posted entries must use the accounting reversal workflow with an explicit period.
    pub fn revert(
        &self,
        organization_id: &str,
        batch_id: &str,
        reverted_by: &str,
    ) -> Result<AccountingImportBatch, String> {
        let mut connection = self.connection()?;
        let transaction = connection
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(db_error)?;

        let member: bool = transaction.query_row(
            "SELECT EXISTS(SELECT 1 FROM organization_members WHERE organization_id=?1 AND user_id=?2)",
            params![organization_id, reverted_by], |row| row.get(0)
        ).map_err(db_error)?;
        if !member {
            return Err("el usuario no pertenece a la organización indicada".to_owned());
        }

        let status: String = transaction
            .query_row(
                "SELECT status FROM accounting_import_batches WHERE organization_id=?1 AND id=?2",
                params![organization_id, batch_id],
                |row| row.get(0),
            )
            .optional()
            .map_err(db_error)?
            .ok_or_else(|| "lote de importación no encontrado".to_owned())?;
        if status != "confirmed" {
            return Err("solo se pueden revertir lotes confirmados".to_owned());
        }

        let mut artifacts_statement = transaction
            .prepare(
                "SELECT artifact_kind,artifact_id FROM accounting_import_artifacts
             WHERE organization_id=?1 AND batch_id=?2 ORDER BY artifact_kind,artifact_id",
            )
            .map_err(db_error)?;
        let artifacts = artifacts_statement
            .query_map(params![organization_id, batch_id], |row| {
                Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
            })
            .map_err(db_error)?
            .collect::<Result<Vec<_>, _>>()
            .map_err(db_error)?;
        drop(artifacts_statement);

        for (kind, artifact_id) in artifacts {
            match kind.as_str() {
                "journal_entry" => {
                    let entry_status: Option<String> = transaction
                        .query_row(
                            "SELECT status FROM journal_entries WHERE organization_id=?1 AND id=?2",
                            params![organization_id, artifact_id],
                            |row| row.get(0),
                        )
                        .optional()
                        .map_err(db_error)?;
                    let entry_status = entry_status.ok_or_else(|| {
                        format!("no se encontró el asiento importado {artifact_id}")
                    })?;
                    match entry_status.as_str() {
                        "draft" => {
                            let deleted = transaction.execute(
                                "DELETE FROM journal_entries WHERE organization_id=?1 AND id=?2 AND status='draft'",
                                params![organization_id,artifact_id]
                            ).map_err(db_error)?;
                            if deleted != 1 {
                                return Err(format!(
                                    "no se pudo retirar el borrador {artifact_id}"
                                ));
                            }
                        }
                        "posted" => {
                            // A posted entry must be reversed through the accounting
                            // application flow, which requires an explicit date and
                            // validates the destination accounting period.
                            return Err(format!(
                                "el asiento {artifact_id} ya está contabilizado; debe revertirse mediante el flujo de reversión contable con una fecha y período válidos"
                            ));
                        }
                        "reversed" => {
                            let has_reversal: bool = transaction.query_row(
                                "SELECT EXISTS(SELECT 1 FROM journal_entries WHERE organization_id=?1 AND reversal_of_entry_id=?2 AND status IN ('posted','reversed'))",
                                params![organization_id,artifact_id], |row| row.get(0)
                            ).map_err(db_error)?;
                            if !has_reversal {
                                return Err(format!(
                                    "el asiento {artifact_id} figura revertido, pero no existe su asiento de reversión"
                                ));
                            }
                        }
                        other => {
                            return Err(format!(
                                "el asiento {artifact_id} tiene un estado no reversible: {other}"
                            ));
                        }
                    }
                }
                "account" => {
                    let changed = transaction.execute(
                        "UPDATE accounts SET is_active=0 WHERE organization_id=?1 AND id=?2 AND is_active=1",
                        params![organization_id,artifact_id]
                    ).map_err(db_error)?;
                    if changed == 0 {
                        let exists: bool = transaction.query_row(
                            "SELECT EXISTS(SELECT 1 FROM accounts WHERE organization_id=?1 AND id=?2)",
                            params![organization_id,artifact_id], |row| row.get(0)
                        ).map_err(db_error)?;
                        if !exists {
                            return Err(format!(
                                "no se encontró la cuenta importada {artifact_id}"
                            ));
                        }
                    }
                }
                other => return Err(format!("tipo de artefacto desconocido: {other}")),
            }
        }

        transaction.execute(
            "UPDATE accounting_import_batches SET status='reverted',reverted_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),reverted_by=?1,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
             WHERE organization_id=?2 AND id=?3 AND status='confirmed'",
            params![reverted_by,organization_id,batch_id]
        ).map_err(db_error)?;
        transaction.execute(
            "INSERT INTO audit_logs(id,organization_id,actor_user_id,action,object_type,object_id,old_value_json,new_value_json,source)
             VALUES (?1,?2,?3,'revert','accounting_import_batch',?4,'{\"status\":\"confirmed\"}','{\"status\":\"reverted\"}','application')",
            params![random_id(&transaction,"aud")?,organization_id,reverted_by,batch_id]
        ).map_err(db_error)?;
        transaction.commit().map_err(db_error)?;
        load_batch_after_commit(self, organization_id, batch_id)
    }

    pub fn abort(
        &self,
        organization_id: &str,
        batch_id: &str,
        aborted_by: &str,
    ) -> Result<(), String> {
        let mut connection = self.connection()?;
        let transaction = connection
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(db_error)?;
        let member: bool = transaction.query_row(
            "SELECT EXISTS(SELECT 1 FROM organization_members WHERE organization_id=?1 AND user_id=?2)",
            params![organization_id, aborted_by], |row| row.get(0)
        ).map_err(db_error)?;
        if !member {
            return Err("el usuario no pertenece a la organización indicada".to_owned());
        }
        let changed = transaction.execute(
            "UPDATE accounting_import_batches SET status='aborted',updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE organization_id=?1 AND id=?2 AND status IN ('staged','validated')",
            params![organization_id,batch_id]
        ).map_err(db_error)?;
        if changed != 1 {
            return Err("lote inexistente o que ya no puede cancelarse".to_owned());
        }
        transaction.execute(
            "INSERT INTO audit_logs(id,organization_id,actor_user_id,action,object_type,object_id,old_value_json,new_value_json,source)
             VALUES (?1,?2,?3,'abort','accounting_import_batch',?4,'{\"status\":\"staged_or_validated\"}','{\"status\":\"aborted\"}','application')",
            params![random_id(&transaction,"aud")?,organization_id,aborted_by,batch_id]
        ).map_err(db_error)?;
        transaction.commit().map_err(db_error)?;
        Ok(())
    }
}

fn random_id(transaction: &rusqlite::Transaction<'_>, prefix: &str) -> Result<String, String> {
    let hex: String = transaction
        .query_row("SELECT lower(hex(randomblob(16)))", [], |row| row.get(0))
        .map_err(db_error)?;
    Ok(format!("{prefix}_{hex}"))
}

fn insert_import_artifact(
    transaction: &rusqlite::Transaction<'_>,
    organization_id: &str,
    batch_id: &str,
    kind: &str,
    artifact_id: &str,
) -> Result<(), String> {
    transaction.execute(
        "INSERT INTO accounting_import_artifacts(id,organization_id,batch_id,artifact_kind,artifact_id) VALUES (?1,?2,?3,?4,?5)",
        params![random_id(transaction, "aia")?,organization_id,batch_id,kind,artifact_id]
    ).map_err(db_error)?;
    Ok(())
}

fn load_batch_after_commit(
    repository: &SqliteAccountingImportRepository,
    organization_id: &str,
    batch_id: &str,
) -> Result<AccountingImportBatch, String> {
    let connection = repository.connection()?;
    load_batch(&connection, organization_id, batch_id)
}

fn parse_account_type(value: &str) -> Result<AccountType, String> {
    match value {
        "asset" => Ok(AccountType::Asset),
        "liability" => Ok(AccountType::Liability),
        "equity" => Ok(AccountType::Equity),
        "income" => Ok(AccountType::Income),
        "cost" => Ok(AccountType::Cost),
        "expense" => Ok(AccountType::Expense),
        _ => Err(format!("tipo de cuenta inválido: {value}")),
    }
}

fn parse_normal_balance(value: &str) -> Result<NormalBalance, String> {
    match value {
        "debit" => Ok(NormalBalance::Debit),
        "credit" => Ok(NormalBalance::Credit),
        _ => Err(format!("naturaleza contable inválida: {value}")),
    }
}

fn parse_period_status(value: &str) -> Result<PeriodStatus, String> {
    match value {
        "open" => Ok(PeriodStatus::Open),
        "adjustment_only" => Ok(PeriodStatus::AdjustmentOnly),
        "closed" => Ok(PeriodStatus::Closed),
        _ => Err(format!("estado de período inválido: {value}")),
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
            if !errors.is_empty() {
                errors.push_str("; ");
            }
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
            AccountingImportSourceType::GeneralJournal
            | AccountingImportSourceType::GeneralLedger
            | AccountingImportSourceType::TrialBalance => {
                if let Some(code) = row.account_code.as_deref() {
                    let account: Option<(String,i64,i64)> = transaction.query_row(
                        "SELECT id,is_active,is_postable FROM accounts WHERE organization_id=?1 AND code=?2",
                        params![organization_id,code], |record| Ok((record.get(0)?,record.get(1)?,record.get(2)?))
                    ).optional().map_err(db_error)?;
                    match account {
                        Some((_, active, postable))
                            if active == 1
                                && (source == AccountingImportSourceType::TrialBalance
                                    || postable == 1) => {}
                        Some(_) => {
                            append_error("la cuenta está inactiva o no permite contabilización")
                        }
                        None => {
                            append_error("la cuenta no existe en el catálogo de esta organización")
                        }
                    }
                }
                if matches!(
                    source,
                    AccountingImportSourceType::GeneralJournal
                        | AccountingImportSourceType::GeneralLedger
                ) {
                    if let Some(date) = row.date.as_deref() {
                        let open_period: bool = transaction.query_row(
                            "SELECT EXISTS(SELECT 1 FROM accounting_periods WHERE organization_id=?1 AND starts_on<=?2 AND ends_on>=?2 AND status='open')",
                            params![organization_id,date], |record| record.get(0)
                        ).map_err(db_error)?;
                        if !open_period {
                            append_error("la fecha no pertenece a un período contable abierto");
                        }
                    }
                    if row.debit_minor == Some(0) && row.credit_minor == Some(0) {
                        append_error("la línea no puede tener débito y crédito en cero");
                    }
                    if let (Some(key), Some(debit), Some(credit), Some(date)) = (
                        row.entry_key.as_deref(),
                        row.debit_minor,
                        row.credit_minor,
                        row.date.as_deref(),
                    ) {
                        // An entry number may be reused on another accounting date.
                        // Keep those independent journal entries from being merged.
                        let group = group_totals
                            .entry((key.to_owned(), date.to_owned()))
                            .or_insert((0, 0, 0, false));
                        if let Some(total) = group.0.checked_add(debit) {
                            group.0 = total;
                        } else {
                            group.3 = true;
                        }
                        if let Some(total) = group.1.checked_add(credit) {
                            group.1 = total;
                        } else {
                            group.3 = true;
                        }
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
                    if exists {
                        append_error("el código ya existe en el catálogo; no se sobrescribirá");
                    }
                }
            }
        }
        if !errors.is_empty() {
            row.validation_status = ledgeria_importing_domain::ImportRowStatus::Invalid;
            row.validation_message = Some(errors);
        } else if duplicate {
            row.validation_status = ledgeria_importing_domain::ImportRowStatus::PossibleDuplicate;
            row.validation_message =
                Some("movimiento duplicado en este archivo o en otro lote activo".to_owned());
        } else {
            row.validation_status = ledgeria_importing_domain::ImportRowStatus::Valid;
            row.validation_message = None;
        }
    }
    if matches!(
        source,
        AccountingImportSourceType::GeneralJournal | AccountingImportSourceType::GeneralLedger
    ) {
        for ((key, date), (debit, credit, line_count, overflow)) in group_totals {
            let message = if overflow {
                Some("el importe total del asiento excede el límite permitido")
            } else if line_count < 2 {
                Some("el asiento debe contener al menos dos líneas")
            } else if debit <= 0 || debit != credit {
                Some(
                    "el asiento no está cuadrado: débitos y créditos deben ser iguales y mayores que cero",
                )
            } else {
                None
            };
            if let Some(message) = message {
                for row in rows.iter_mut().filter(|row| {
                    row.entry_key.as_deref() == Some(key.as_str())
                        && row.date.as_deref() == Some(date.as_str())
                }) {
                    row.validation_status = ledgeria_importing_domain::ImportRowStatus::Invalid;
                    let existing = row.validation_message.get_or_insert_with(String::new);
                    if !existing.is_empty() {
                        existing.push_str("; ");
                    }
                    existing.push_str(message);
                }
            }
        }
    }
    Ok(())
}

fn load_batch(
    connection: &Connection,
    organization_id: &str,
    batch_id: &str,
) -> Result<AccountingImportBatch, String> {
    connection.query_row(
        "SELECT id,organization_id,source_type,original_name,source_sha256,status,total_rows,valid_rows,invalid_rows,duplicate_rows,created_at FROM accounting_import_batches WHERE organization_id=?1 AND id=?2",
        params![organization_id,batch_id], batch_from_row
    ).optional().map_err(db_error)?.ok_or_else(|| "lote de importación no encontrado".to_owned())
}

fn batch_from_row(row: &rusqlite::Row<'_>) -> rusqlite::Result<AccountingImportBatch> {
    Ok(AccountingImportBatch {
        id: row.get(0)?,
        organization_id: row.get(1)?,
        source_type: row.get(2)?,
        file_name: row.get(3)?,
        source_file_hash: row.get(4)?,
        status: row.get(5)?,
        total_rows: row.get(6)?,
        valid_rows: row.get(7)?,
        invalid_rows: row.get(8)?,
        duplicate_rows: row.get(9)?,
        created_at: row.get(10)?,
    })
}

fn db_error(error: rusqlite::Error) -> String {
    error.to_string()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn setup_database() -> (PathBuf, crate::LocalWorkspace) {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path =
            std::env::temp_dir().join(format!("kenjibalance-accounting-import-{nonce}.sqlite3"));
        let mut database = crate::Database::open(&path).unwrap();
        let workspace = database
            .create_local_workspace("Importación de prueba")
            .unwrap();
        drop(database);
        (path, workspace)
    }

    fn row(
        source_row_number: i64,
        entry_key: Option<&str>,
        date: Option<&str>,
        account_code: &str,
        debit_minor: Option<i64>,
        credit_minor: Option<i64>,
    ) -> NormalizedAccountingImportRow {
        NormalizedAccountingImportRow {
            source_row_number,
            raw_json: "[]".to_owned(),
            entry_key: entry_key.map(str::to_owned),
            date: date.map(str::to_owned),
            description: Some("Importación de prueba".to_owned()),
            account_code: Some(account_code.to_owned()),
            account_name: None,
            account_type: None,
            normal_balance: None,
            debit_minor,
            credit_minor,
            balance_minor: None,
            fingerprint: format!("fingerprint-{source_row_number}"),
            validation_status: ledgeria_importing_domain::ImportRowStatus::Valid,
            validation_message: None,
        }
    }

    fn cleanup(path: &std::path::Path) {
        let _ = std::fs::remove_file(path);
        let _ = std::fs::remove_file(path.with_extension("sqlite3-wal"));
        let _ = std::fs::remove_file(path.with_extension("sqlite3-shm"));
    }

    #[test]
    fn accounting_import_reads_and_abort_require_organization_membership() {
        let (path, workspace) = setup_database();
        let repository = SqliteAccountingImportRepository::new(path.clone());
        let staging = repository
            .stage(StageAccountingImportCommand {
                organization_id: workspace.organization_id.clone(),
                created_by: workspace.user_id.clone(),
                source_type: AccountingImportSourceType::ChartOfAccounts,
                file_name: "catalogo-autorizacion.csv".to_owned(),
                source_file_hash: "c".repeat(64),
                source_format: "csv".to_owned(),
                sheet_name: None,
                mapping_json: "{}".to_owned(),
                rows: vec![NormalizedAccountingImportRow {
                    source_row_number: 2,
                    raw_json: "[\"1000\",\"Caja\"]".to_owned(),
                    entry_key: None,
                    date: None,
                    description: None,
                    account_code: Some("1000".to_owned()),
                    account_name: Some("Caja".to_owned()),
                    account_type: Some(AccountType::Asset),
                    normal_balance: Some(NormalBalance::Debit),
                    debit_minor: None,
                    credit_minor: None,
                    balance_minor: None,
                    fingerprint: "account-1000-auth".to_owned(),
                    validation_status: ledgeria_importing_domain::ImportRowStatus::Valid,
                    validation_message: None,
                }],
            })
            .unwrap();

        assert!(
            repository
                .get(
                    &workspace.organization_id,
                    &staging.batch.id,
                    "not-a-member"
                )
                .is_err()
        );
        assert!(
            repository
                .list(&workspace.organization_id, "not-a-member")
                .is_err()
        );
        assert!(
            repository
                .abort(
                    &workspace.organization_id,
                    &staging.batch.id,
                    "not-a-member"
                )
                .is_err()
        );

        let still_staged = repository
            .get(
                &workspace.organization_id,
                &staging.batch.id,
                &workspace.user_id,
            )
            .unwrap();
        assert_eq!(still_staged.batch.status, "staged");
        repository
            .abort(
                &workspace.organization_id,
                &staging.batch.id,
                &workspace.user_id,
            )
            .unwrap();

        let connection = open_configured(&path).unwrap();
        let audit_count: i64 = connection.query_row(
            "SELECT COUNT(*) FROM audit_logs WHERE organization_id=?1 AND actor_user_id=?2 AND action='abort' AND object_id=?3",
            params![workspace.organization_id, workspace.user_id, staging.batch.id], |record| record.get(0)
        ).unwrap();
        assert_eq!(audit_count, 1);
        drop(connection);
        cleanup(&path);
    }

    #[test]
    fn confirming_chart_import_creates_accounts_and_is_idempotently_rejected_afterward() {
        let (path, workspace) = setup_database();
        let repository = SqliteAccountingImportRepository::new(path.clone());
        let staging = repository
            .stage(StageAccountingImportCommand {
                organization_id: workspace.organization_id.clone(),
                created_by: workspace.user_id.clone(),
                source_type: AccountingImportSourceType::ChartOfAccounts,
                file_name: "catalogo.csv".to_owned(),
                source_file_hash: "a".repeat(64),
                source_format: "csv".to_owned(),
                sheet_name: None,
                mapping_json: "{}".to_owned(),
                rows: vec![NormalizedAccountingImportRow {
                    source_row_number: 2,
                    raw_json: "[]".to_owned(),
                    entry_key: None,
                    date: None,
                    description: None,
                    account_code: Some("1000".to_owned()),
                    account_name: Some("Caja".to_owned()),
                    account_type: Some(AccountType::Asset),
                    normal_balance: Some(NormalBalance::Debit),
                    debit_minor: None,
                    credit_minor: None,
                    balance_minor: None,
                    fingerprint: "account-1000".to_owned(),
                    validation_status: ledgeria_importing_domain::ImportRowStatus::Valid,
                    validation_message: None,
                }],
            })
            .unwrap();

        let confirmation = repository
            .confirm(
                &workspace.organization_id,
                &staging.batch.id,
                &workspace.user_id,
            )
            .unwrap();
        assert_eq!(confirmation.batch.status, "confirmed");
        assert_eq!(confirmation.created_account_ids.len(), 1);
        assert!(confirmation.created_journal_entry_ids.is_empty());
        assert!(
            repository
                .confirm(
                    &workspace.organization_id,
                    &staging.batch.id,
                    &workspace.user_id
                )
                .is_err()
        );

        let connection = open_configured(&path).unwrap();
        let count: i64 = connection
            .query_row(
                "SELECT COUNT(*) FROM accounts WHERE organization_id=?1 AND code='1000'",
                params![workspace.organization_id],
                |record| record.get(0),
            )
            .unwrap();
        let artifacts: i64 = connection.query_row(
            "SELECT COUNT(*) FROM accounting_import_artifacts WHERE batch_id=?1 AND artifact_kind='account'",
            params![staging.batch.id], |record| record.get(0)
        ).unwrap();
        assert_eq!(count, 1);
        assert_eq!(artifacts, 1);
        let confirmation_audit: i64 = connection.query_row(
            "SELECT COUNT(*) FROM audit_logs WHERE organization_id=?1 AND actor_user_id=?2 AND action='confirm' AND object_type='accounting_import_batch' AND object_id=?3",
            params![workspace.organization_id, workspace.user_id, staging.batch.id], |record| record.get(0)
        ).unwrap();
        assert_eq!(confirmation_audit, 1);
        drop(connection);
        let reverted = repository
            .revert(
                &workspace.organization_id,
                &staging.batch.id,
                &workspace.user_id,
            )
            .unwrap();
        assert_eq!(reverted.status, "reverted");
        assert!(
            repository
                .revert(
                    &workspace.organization_id,
                    &staging.batch.id,
                    &workspace.user_id
                )
                .is_err()
        );
        let connection = open_configured(&path).unwrap();
        let active: i64 = connection
            .query_row(
                "SELECT is_active FROM accounts WHERE organization_id=?1 AND code='1000'",
                params![workspace.organization_id],
                |record| record.get(0),
            )
            .unwrap();
        let retained_artifacts: i64 = connection
            .query_row(
                "SELECT COUNT(*) FROM accounting_import_artifacts WHERE batch_id=?1",
                params![staging.batch.id],
                |record| record.get(0),
            )
            .unwrap();
        let audit_count: i64 = connection.query_row(
            "SELECT COUNT(*) FROM audit_logs WHERE object_type='accounting_import_batch' AND object_id=?1 AND action='revert'",
            params![staging.batch.id], |record| record.get(0)
        ).unwrap();
        assert_eq!(active, 0);
        assert_eq!(retained_artifacts, 1);
        assert_eq!(audit_count, 1);
        drop(connection);
        cleanup(&path);
    }

    #[test]
    fn confirming_journal_import_creates_only_balanced_drafts_in_one_batch() {
        let (path, workspace) = setup_database();
        let connection = open_configured(&path).unwrap();
        connection.execute(
            "INSERT INTO accounts(id,organization_id,code,name,account_type,normal_balance,is_postable,is_active) VALUES
             ('cash',?1,'1000','Caja','asset','debit',1,1),
             ('income',?1,'4000','Ingresos','income','credit',1,1)",
            params![workspace.organization_id],
        ).unwrap();
        connection.execute(
            "INSERT INTO accounting_periods(id,organization_id,name,starts_on,ends_on,status) VALUES
             ('period-2026',?1,'2026','2026-01-01','2026-12-31','open')",
            params![workspace.organization_id],
        ).unwrap();
        drop(connection);

        let repository = SqliteAccountingImportRepository::new(path.clone());
        let staging = repository
            .stage(StageAccountingImportCommand {
                organization_id: workspace.organization_id.clone(),
                created_by: workspace.user_id.clone(),
                source_type: AccountingImportSourceType::GeneralJournal,
                file_name: "diario.csv".to_owned(),
                source_file_hash: "b".repeat(64),
                source_format: "csv".to_owned(),
                sheet_name: None,
                mapping_json: "{}".to_owned(),
                rows: vec![
                    row(
                        2,
                        Some("JV-1"),
                        Some("2026-01-15"),
                        "1000",
                        Some(12500),
                        Some(0),
                    ),
                    row(
                        3,
                        Some("JV-1"),
                        Some("2026-01-15"),
                        "4000",
                        Some(0),
                        Some(12500),
                    ),
                ],
            })
            .unwrap();

        let confirmation = repository
            .confirm(
                &workspace.organization_id,
                &staging.batch.id,
                &workspace.user_id,
            )
            .unwrap();
        assert_eq!(confirmation.batch.status, "confirmed");
        assert_eq!(confirmation.created_journal_entry_ids.len(), 1);
        assert!(confirmation.created_account_ids.is_empty());

        let connection = open_configured(&path).unwrap();
        let status: String = connection
            .query_row(
                "SELECT status FROM journal_entries WHERE id=?1",
                params![confirmation.created_journal_entry_ids[0]],
                |record| record.get(0),
            )
            .unwrap();
        let line_count: i64 = connection
            .query_row(
                "SELECT COUNT(*) FROM journal_entry_lines WHERE journal_entry_id=?1",
                params![confirmation.created_journal_entry_ids[0]],
                |record| record.get(0),
            )
            .unwrap();
        let artifact_count: i64 = connection.query_row(
            "SELECT COUNT(*) FROM accounting_import_artifacts WHERE batch_id=?1 AND artifact_kind='journal_entry'",
            params![staging.batch.id], |record| record.get(0)
        ).unwrap();
        assert_eq!(status, "draft");
        assert_eq!(line_count, 2);
        assert_eq!(artifact_count, 1);
        assert!(
            repository
                .confirm(
                    &workspace.organization_id,
                    &staging.batch.id,
                    &workspace.user_id
                )
                .is_err()
        );
        drop(connection);
        let reverted = repository
            .revert(
                &workspace.organization_id,
                &staging.batch.id,
                &workspace.user_id,
            )
            .unwrap();
        assert_eq!(reverted.status, "reverted");
        let connection = open_configured(&path).unwrap();
        let remaining: i64 = connection
            .query_row(
                "SELECT COUNT(*) FROM journal_entries WHERE id=?1",
                params![confirmation.created_journal_entry_ids[0]],
                |record| record.get(0),
            )
            .unwrap();
        let retained_artifacts: i64 = connection
            .query_row(
                "SELECT COUNT(*) FROM accounting_import_artifacts WHERE batch_id=?1",
                params![staging.batch.id],
                |record| record.get(0),
            )
            .unwrap();
        assert_eq!(remaining, 0);
        assert_eq!(retained_artifacts, 1);
        drop(connection);
        assert!(
            repository
                .revert(
                    &workspace.organization_id,
                    &staging.batch.id,
                    &workspace.user_id
                )
                .is_err()
        );
        cleanup(&path);
    }
}
