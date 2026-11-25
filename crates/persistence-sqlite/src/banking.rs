use std::path::PathBuf;

use ledgeria_accounting_domain::{AccountType, AccountingDate};
use ledgeria_banking_application::{
    BankImportPreview, BankImportRowPreview, BankingRepository, BankingRepositoryError,
    CreateBankAccountCommand, CreateManualBankTransactionCommand, StageBankImportCommand,
};
use ledgeria_banking_domain::{
    BankAccount, BankAccountSummary, BankAccountType, BankDirection, BankTransaction,
    BankTransactionSource, MatchCandidate, Reconciliation, ReconciliationStatus,
};
use ledgeria_importing_domain::{ImportRowStatus, NormalizedBankRow};
use rusqlite::{Connection, OptionalExtension, TransactionBehavior, params};

use crate::open_configured;

type BankImportRowRaw = (
    String,
    String,
    String,
    i64,
    Option<i64>,
    Option<String>,
    Option<String>,
    String,
);

#[derive(Clone)]
pub struct SqliteBankingRepository {
    path: PathBuf,
}
impl SqliteBankingRepository {
    pub fn new(path: PathBuf) -> Self {
        Self { path }
    }
    fn connection(&self) -> Result<Connection, BankingRepositoryError> {
        open_configured(&self.path).map_err(err)
    }
}

impl BankingRepository for SqliteBankingRepository {
    fn new_id(&self, prefix: &str) -> Result<String, BankingRepositoryError> {
        let c = self.connection()?;
        c.query_row(
            "SELECT ?1 || '_' || lower(hex(randomblob(16)))",
            [prefix],
            |r| r.get(0),
        )
        .map_err(err)
    }
    fn ledger_account_type(
        &self,
        organization_id: &str,
        account_id: &str,
    ) -> Result<AccountType, BankingRepositoryError> {
        let c = self.connection()?;
        let v: String = c
            .query_row(
                "SELECT account_type FROM accounts WHERE organization_id=?1 AND id=?2",
                params![organization_id, account_id],
                |r| r.get(0),
            )
            .map_err(err)?;
        parse_account_type(&v)
    }
    fn create_bank_account(
        &self,
        command: &CreateBankAccountCommand,
    ) -> Result<BankAccount, BankingRepositoryError> {
        let c = self.connection()?;
        let id = self.new_id("ba")?;
        c.execute("INSERT INTO bank_accounts(id,organization_id,name,institution_name,account_type,currency_code,ledger_account_id,opening_balance_minor,opening_balance_date,masked_identifier) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10)",params![id,command.organization_id,command.name.trim(),command.institution_name,command.account_type.as_str(),command.currency_code,command.ledger_account_id,command.opening_balance_minor,command.opening_balance_date,command.masked_identifier]).map_err(err)?;
        load_bank_account(&c, &command.organization_id, &id)
    }
    fn list_bank_accounts(
        &self,
        organization_id: &str,
    ) -> Result<Vec<BankAccount>, BankingRepositoryError> {
        let c = self.connection()?;
        let mut s=c.prepare("SELECT id,organization_id,name,institution_name,account_type,currency_code,ledger_account_id,opening_balance_minor,opening_balance_date,masked_identifier,is_active FROM bank_accounts WHERE organization_id=?1 ORDER BY name COLLATE NOCASE").map_err(err)?;
        let rows = s
            .query_map([organization_id], row_bank_account)
            .map_err(err)?;
        collect(rows)
    }
    fn account_summary(
        &self,
        organization_id: &str,
        bank_account_id: &str,
    ) -> Result<BankAccountSummary, BankingRepositoryError> {
        let c = self.connection()?;
        let account = load_bank_account(&c, organization_id, bank_account_id)?;
        let statement = statement_balance(&c, &account, None)?;
        let ledger = ledger_balance(&c, &account, None)?;
        let reconciled = reconciled_balance(&c, &account)?;
        let unmatched=c.query_row("SELECT COUNT(*) FROM bank_transactions_status WHERE organization_id=?1 AND bank_account_id=?2 AND is_matched=0 AND is_reconciled=0",params![organization_id,bank_account_id],|r|r.get(0)).map_err(err)?;
        Ok(BankAccountSummary {
            account,
            statement_balance_minor: statement,
            ledger_balance_minor: ledger,
            reconciled_balance_minor: reconciled,
            unmatched_count: unmatched,
        })
    }
    fn create_manual_transaction(
        &self,
        command: &CreateManualBankTransactionCommand,
    ) -> Result<BankTransaction, BankingRepositoryError> {
        let c = self.connection()?;
        let id = self.new_id("bt")?;
        c.execute("INSERT INTO bank_transactions(id,organization_id,bank_account_id,transaction_date,description,direction,amount_minor,balance_minor,reference,source_kind,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,'manual',?10)",params![id,command.organization_id,command.bank_account_id,command.date,command.description.trim(),command.direction.as_str(),command.amount_minor,command.balance_minor,command.reference,command.created_by]).map_err(err)?;
        load_bank_transaction(&c, &command.organization_id, &id)
    }
    fn list_transactions(
        &self,
        organization_id: &str,
        bank_account_id: &str,
    ) -> Result<Vec<BankTransaction>, BankingRepositoryError> {
        let c = self.connection()?;
        let sql = TRANSACTION_SELECT.to_owned()
            + " WHERE organization_id=?1 AND bank_account_id=?2 ORDER BY transaction_date DESC,id DESC";
        let mut s = c.prepare(&sql).map_err(err)?;
        let rows = s
            .query_map(
                params![organization_id, bank_account_id],
                row_bank_transaction,
            )
            .map_err(err)?;
        collect(rows)
    }
    fn find_duplicate(
        &self,
        organization_id: &str,
        bank_account_id: &str,
        fingerprint: &str,
    ) -> Result<Option<String>, BankingRepositoryError> {
        let c = self.connection()?;
        c.query_row("SELECT id FROM bank_transactions WHERE organization_id=?1 AND bank_account_id=?2 AND fingerprint=?3 ORDER BY created_at LIMIT 1",params![organization_id,bank_account_id,fingerprint],|r|r.get(0)).optional().map_err(err)
    }
    fn stage_import(
        &self,
        command: &StageBankImportCommand,
        rows: &[(NormalizedBankRow, Option<String>, bool)],
    ) -> Result<BankImportPreview, BankingRepositoryError> {
        let mut c = self.connection()?;
        let tx = c
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(err)?;
        let batch_id = new_id_tx(&tx, "bib")?;
        let mapping_json = serde_json::to_string(&command.mapping).map_err(err)?;
        let valid = rows
            .iter()
            .filter(|(r, _, _)| r.validation_status == ImportRowStatus::Valid)
            .count() as i64;
        let duplicates = rows
            .iter()
            .filter(|(r, _, _)| r.validation_status == ImportRowStatus::PossibleDuplicate)
            .count() as i64;
        let invalid = rows
            .iter()
            .filter(|(r, _, _)| r.validation_status == ImportRowStatus::Invalid)
            .count() as i64;
        tx.execute("INSERT INTO bank_import_batches(id,organization_id,bank_account_id,source_file_name,source_file_hash,source_format,sheet_name,column_mapping_json,total_rows,valid_rows,duplicate_rows,invalid_rows,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13)",params![batch_id,command.organization_id,command.bank_account_id,command.file_name,command.source_file_hash,command.format.as_str(),command.sheet_name,mapping_json,rows.len() as i64,valid,duplicates,invalid,command.created_by]).map_err(err)?;
        for (row, duplicate, selected) in rows {
            let id = new_id_tx(&tx, "bir")?;
            tx.execute("INSERT INTO bank_import_rows(id,organization_id,import_batch_id,source_row_number,raw_json,transaction_date,description,direction,amount_minor,balance_minor,reference,fingerprint,validation_status,validation_message,duplicate_of_transaction_id,selected) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16)",params![id,command.organization_id,batch_id,row.source_row_number,row.raw_json,row.transaction_date,row.description,row.direction.map(|v|v.as_str()),row.amount_minor,row.balance_minor,row.reference,row.fingerprint,row.validation_status.as_str(),row.validation_message,duplicate,*selected as i64]).map_err(err)?;
        }
        tx.commit().map_err(err)?;
        load_import_preview(&c, &command.organization_id, &batch_id)
    }
    fn confirm_import(
        &self,
        organization_id: &str,
        batch_id: &str,
        selected_row_ids: &[String],
        created_by: &str,
    ) -> Result<Vec<BankTransaction>, BankingRepositoryError> {
        let mut c = self.connection()?;
        let tx = c
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(err)?;
        let status: String = tx
            .query_row(
                "SELECT status FROM bank_import_batches WHERE organization_id=?1 AND id=?2",
                params![organization_id, batch_id],
                |r| r.get(0),
            )
            .map_err(err)?;
        if status != "previewed" {
            return Err(BankingRepositoryError::new("import_batch_not_previewable"));
        }
        let account_id:String=tx.query_row("SELECT bank_account_id FROM bank_import_batches WHERE organization_id=?1 AND id=?2",params![organization_id,batch_id],|r|r.get(0)).map_err(err)?;
        let mut created_ids = Vec::new();
        for row_id in selected_row_ids {
            let row:BankImportRowRaw=tx.query_row("SELECT transaction_date,description,direction,amount_minor,balance_minor,reference,fingerprint,raw_json FROM bank_import_rows WHERE organization_id=?1 AND import_batch_id=?2 AND id=?3 AND validation_status IN ('valid','possible_duplicate')",params![organization_id,batch_id,row_id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?,r.get(6)?,r.get(7)?))).map_err(err)?;
            let id = new_id_tx(&tx, "bt")?;
            tx.execute("INSERT INTO bank_transactions(id,organization_id,bank_account_id,transaction_date,description,direction,amount_minor,balance_minor,reference,source_kind,import_batch_id,import_row_id,fingerprint,raw_json,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,'import',?10,?11,?12,?13,?14)",params![id,organization_id,account_id,row.0,row.1,row.2,row.3,row.4,row.5,batch_id,row_id,row.6,row.7,created_by]).map_err(err)?;
            tx.execute(
                "UPDATE bank_import_rows SET selected=1 WHERE organization_id=?1 AND id=?2",
                params![organization_id, row_id],
            )
            .map_err(err)?;
            created_ids.push(id);
        }
        tx.execute("UPDATE bank_import_batches SET status='imported',imported_rows=?3,confirmed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE organization_id=?1 AND id=?2",params![organization_id,batch_id,created_ids.len() as i64]).map_err(err)?;
        tx.commit().map_err(err)?;
        created_ids
            .iter()
            .map(|id| load_bank_transaction(&c, organization_id, id))
            .collect()
    }
    fn match_candidates(
        &self,
        organization_id: &str,
        bank_transaction_id: &str,
    ) -> Result<Vec<MatchCandidate>, BankingRepositoryError> {
        let c = self.connection()?;
        let (account, txn) =
            load_account_and_transaction(&c, organization_id, bank_transaction_id)?;
        let (debit, credit) = account.expected_ledger_effect(txn.direction, txn.amount_minor);
        let mut s=c.prepare("SELECT jel.id,je.id,je.entry_number,je.entry_date,je.description,jel.description,CASE WHEN ?4>0 THEN jel.debit_minor ELSE jel.credit_minor END,ABS(CAST(julianday(je.entry_date)-julianday(?3) AS INTEGER)) FROM journal_entry_lines jel JOIN journal_entries je ON je.organization_id=jel.organization_id AND je.id=jel.journal_entry_id LEFT JOIN bank_transaction_matches m ON m.organization_id=jel.organization_id AND m.journal_entry_line_id=jel.id WHERE jel.organization_id=?1 AND jel.account_id=?2 AND je.status='posted' AND je.entry_date BETWEEN date(?3,'-3 day') AND date(?3,'+3 day') AND jel.debit_minor=?4 AND jel.credit_minor=?5 AND m.id IS NULL ORDER BY ABS(julianday(je.entry_date)-julianday(?3)),je.entry_number LIMIT 20").map_err(err)?;
        let rows = s
            .query_map(
                params![
                    organization_id,
                    account.ledger_account_id,
                    txn.date.as_str(),
                    debit,
                    credit
                ],
                |r| {
                    Ok(MatchCandidate {
                        journal_entry_line_id: r.get(0)?,
                        journal_entry_id: r.get(1)?,
                        entry_number: r.get(2)?,
                        date: date_from_sql(r.get::<_, String>(3)?)?,
                        entry_description: r.get(4)?,
                        line_description: r.get(5)?,
                        amount_minor: r.get(6)?,
                        day_distance: r.get(7)?,
                    })
                },
            )
            .map_err(err)?;
        collect(rows)
    }
    fn match_transaction(
        &self,
        organization_id: &str,
        bank_transaction_id: &str,
        journal_entry_line_id: &str,
        matched_by: &str,
    ) -> Result<BankTransaction, BankingRepositoryError> {
        let c = self.connection()?;
        let id = self.new_id("btm")?;
        c.execute("INSERT INTO bank_transaction_matches(id,organization_id,bank_transaction_id,journal_entry_line_id,matched_by) VALUES (?1,?2,?3,?4,?5)",params![id,organization_id,bank_transaction_id,journal_entry_line_id,matched_by]).map_err(err)?;
        load_bank_transaction(&c, organization_id, bank_transaction_id)
    }
    fn unmatch_transaction(
        &self,
        organization_id: &str,
        bank_transaction_id: &str,
    ) -> Result<BankTransaction, BankingRepositoryError> {
        let c = self.connection()?;
        c.execute("DELETE FROM bank_transaction_matches WHERE organization_id=?1 AND bank_transaction_id=?2",params![organization_id,bank_transaction_id]).map_err(err)?;
        load_bank_transaction(&c, organization_id, bank_transaction_id)
    }
    #[allow(clippy::too_many_arguments)]
    fn start_reconciliation(
        &self,
        organization_id: &str,
        bank_account_id: &str,
        starts_on: &str,
        ends_on: &str,
        statement_ending_balance_minor: i64,
        notes: Option<&str>,
        created_by: &str,
    ) -> Result<Reconciliation, BankingRepositoryError> {
        let c = self.connection()?;
        let account = load_bank_account(&c, organization_id, bank_account_id)?;
        let ledger = ledger_balance(&c, &account, Some(ends_on))?;
        let id = self.new_id("rec")?;
        c.execute("INSERT INTO reconciliations(id,organization_id,bank_account_id,starts_on,ends_on,statement_ending_balance_minor,ledger_ending_balance_minor,difference_minor,notes,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10)",params![id,organization_id,bank_account_id,starts_on,ends_on,statement_ending_balance_minor,ledger,statement_ending_balance_minor-ledger,notes,created_by]).map_err(err)?;
        load_reconciliation(&c, organization_id, &id)
    }
    fn complete_reconciliation(
        &self,
        organization_id: &str,
        reconciliation_id: &str,
    ) -> Result<Reconciliation, BankingRepositoryError> {
        let mut c = self.connection()?;
        let tx = c
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(err)?;
        let (account_id,starts,ends,statement,status):(String,String,String,i64,String)=tx.query_row("SELECT bank_account_id,starts_on,ends_on,statement_ending_balance_minor,status FROM reconciliations WHERE organization_id=?1 AND id=?2",params![organization_id,reconciliation_id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?))).map_err(err)?;
        if status != "draft" {
            return Err(BankingRepositoryError::new(
                "reconciliation_already_completed",
            ));
        }
        let account = load_bank_account(&tx, organization_id, &account_id)?;
        let ledger = ledger_balance(&tx, &account, Some(&ends))?;
        let difference = statement - ledger;
        if difference != 0 {
            return Err(BankingRepositoryError::new(format!(
                "reconciliation_difference:{difference}"
            )));
        }
        let unmatched:i64=tx.query_row("SELECT COUNT(*) FROM bank_transactions_status s WHERE s.organization_id=?1 AND s.bank_account_id=?2 AND s.transaction_date BETWEEN ?3 AND ?4 AND s.is_reconciled=0 AND s.is_matched=0",params![organization_id,account_id,starts,ends],|r|r.get(0)).map_err(err)?;
        if unmatched > 0 {
            return Err(BankingRepositoryError::new(
                "reconciliation_has_unmatched_transactions",
            ));
        }
        let mut s=tx.prepare("SELECT s.id,s.journal_entry_line_id,s.amount_minor,s.direction FROM bank_transactions_status s WHERE s.organization_id=?1 AND s.bank_account_id=?2 AND s.transaction_date BETWEEN ?3 AND ?4 AND s.is_reconciled=0 AND s.is_matched=1 ORDER BY s.transaction_date,s.id").map_err(err)?;
        let items = s
            .query_map(params![organization_id, account_id, starts, ends], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, i64>(2)?,
                    r.get::<_, String>(3)?,
                ))
            })
            .map_err(err)?
            .collect::<Result<Vec<_>, _>>()
            .map_err(err)?;
        drop(s);
        for (bt, line, amount, direction) in items {
            let id = new_id_tx(&tx, "ri")?;
            tx.execute("INSERT INTO reconciliation_items(id,organization_id,reconciliation_id,bank_transaction_id,journal_entry_line_id,amount_minor,direction) VALUES (?1,?2,?3,?4,?5,?6,?7)",params![id,organization_id,reconciliation_id,bt,line,amount,direction]).map_err(err)?;
        }
        tx.execute("UPDATE reconciliations SET ledger_ending_balance_minor=?3,difference_minor=0,status='completed',completed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE organization_id=?1 AND id=?2",params![organization_id,reconciliation_id,ledger]).map_err(err)?;
        tx.commit().map_err(err)?;
        load_reconciliation(&c, organization_id, reconciliation_id)
    }
    fn list_reconciliations(
        &self,
        organization_id: &str,
        bank_account_id: &str,
    ) -> Result<Vec<Reconciliation>, BankingRepositoryError> {
        let c = self.connection()?;
        let mut s=c.prepare("SELECT id FROM reconciliations WHERE organization_id=?1 AND bank_account_id=?2 ORDER BY ends_on DESC,created_at DESC").map_err(err)?;
        let ids = s
            .query_map(params![organization_id, bank_account_id], |r| {
                r.get::<_, String>(0)
            })
            .map_err(err)?
            .collect::<Result<Vec<_>, _>>()
            .map_err(err)?;
        ids.iter()
            .map(|id| load_reconciliation(&c, organization_id, id))
            .collect()
    }
}

const TRANSACTION_SELECT: &str = "SELECT id,organization_id,bank_account_id,transaction_date,description,direction,amount_minor,balance_minor,reference,source_kind,import_batch_id,fingerprint,is_matched,journal_entry_line_id,is_reconciled FROM bank_transactions_status";
fn row_bank_account(r: &rusqlite::Row<'_>) -> rusqlite::Result<BankAccount> {
    Ok(BankAccount {
        id: r.get(0)?,
        organization_id: r.get(1)?,
        name: r.get(2)?,
        institution_name: r.get(3)?,
        account_type: parse_bank_account_type_sql(&r.get::<_, String>(4)?)?,
        currency_code: r.get(5)?,
        ledger_account_id: r.get(6)?,
        opening_balance_minor: r.get(7)?,
        opening_balance_date: date_from_sql(r.get::<_, String>(8)?)?,
        masked_identifier: r.get(9)?,
        is_active: r.get::<_, i64>(10)? != 0,
    })
}
fn load_bank_account(
    c: &Connection,
    org: &str,
    id: &str,
) -> Result<BankAccount, BankingRepositoryError> {
    c.query_row("SELECT id,organization_id,name,institution_name,account_type,currency_code,ledger_account_id,opening_balance_minor,opening_balance_date,masked_identifier,is_active FROM bank_accounts WHERE organization_id=?1 AND id=?2",params![org,id],row_bank_account).map_err(err)
}
fn row_bank_transaction(r: &rusqlite::Row<'_>) -> rusqlite::Result<BankTransaction> {
    Ok(BankTransaction {
        id: r.get(0)?,
        organization_id: r.get(1)?,
        bank_account_id: r.get(2)?,
        date: date_from_sql(r.get::<_, String>(3)?)?,
        description: r.get(4)?,
        direction: parse_direction_sql(&r.get::<_, String>(5)?)?,
        amount_minor: r.get(6)?,
        balance_minor: r.get(7)?,
        reference: r.get(8)?,
        source_kind: parse_source_sql(&r.get::<_, String>(9)?)?,
        import_batch_id: r.get(10)?,
        fingerprint: r.get(11)?,
        is_matched: r.get::<_, i64>(12)? != 0,
        journal_entry_line_id: r.get(13)?,
        is_reconciled: r.get::<_, i64>(14)? != 0,
    })
}
fn load_bank_transaction(
    c: &Connection,
    org: &str,
    id: &str,
) -> Result<BankTransaction, BankingRepositoryError> {
    let sql = format!("{} WHERE organization_id=?1 AND id=?2", TRANSACTION_SELECT);
    c.query_row(&sql, params![org, id], row_bank_transaction)
        .map_err(err)
}
fn load_account_and_transaction(
    c: &Connection,
    org: &str,
    txn: &str,
) -> Result<(BankAccount, BankTransaction), BankingRepositoryError> {
    let bt = load_bank_transaction(c, org, txn)?;
    let ba = load_bank_account(c, org, &bt.bank_account_id)?;
    Ok((ba, bt))
}
fn load_import_preview(
    c: &Connection,
    org: &str,
    batch: &str,
) -> Result<BankImportPreview, BankingRepositoryError> {
    let head:(String,String,i64,i64,i64,i64)=c.query_row("SELECT source_file_name,status,total_rows,valid_rows,duplicate_rows,invalid_rows FROM bank_import_batches WHERE organization_id=?1 AND id=?2",params![org,batch],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?))).map_err(err)?;
    let mut s=c.prepare("SELECT id,source_row_number,transaction_date,description,direction,amount_minor,balance_minor,reference,validation_status,validation_message,duplicate_of_transaction_id,selected FROM bank_import_rows WHERE organization_id=?1 AND import_batch_id=?2 ORDER BY source_row_number").map_err(err)?;
    let rows = s
        .query_map(params![org, batch], |r| {
            Ok(BankImportRowPreview {
                id: r.get(0)?,
                source_row_number: r.get(1)?,
                transaction_date: r.get(2)?,
                description: r.get(3)?,
                direction: r
                    .get::<_, Option<String>>(4)?
                    .as_deref()
                    .map(parse_direction_sql)
                    .transpose()?,
                amount_minor: r.get(5)?,
                balance_minor: r.get(6)?,
                reference: r.get(7)?,
                validation_status: r.get(8)?,
                validation_message: r.get(9)?,
                duplicate_of_transaction_id: r.get(10)?,
                selected: r.get::<_, i64>(11)? != 0,
            })
        })
        .map_err(err)?;
    Ok(BankImportPreview {
        batch_id: batch.to_owned(),
        file_name: head.0,
        status: head.1,
        total_rows: head.2,
        valid_rows: head.3,
        duplicate_rows: head.4,
        invalid_rows: head.5,
        rows: rows.collect::<Result<Vec<_>, _>>().map_err(err)?,
    })
}
fn load_reconciliation(
    c: &Connection,
    org: &str,
    id: &str,
) -> Result<Reconciliation, BankingRepositoryError> {
    let (id,org,account,start,end,statement,ledger,diff,status,notes):(String,String,String,String,String,i64,i64,i64,String,Option<String>)=c.query_row("SELECT id,organization_id,bank_account_id,starts_on,ends_on,statement_ending_balance_minor,ledger_ending_balance_minor,difference_minor,status,notes FROM reconciliations WHERE organization_id=?1 AND id=?2",params![org,id],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?,r.get(6)?,r.get(7)?,r.get(8)?,r.get(9)?))).map_err(err)?;
    let matched=c.query_row("SELECT COUNT(*) FROM bank_transactions_status WHERE organization_id=?1 AND bank_account_id=?2 AND transaction_date BETWEEN ?3 AND ?4 AND is_matched=1",params![org,account,start,end],|r|r.get(0)).map_err(err)?;
    let unmatched=c.query_row("SELECT COUNT(*) FROM bank_transactions_status WHERE organization_id=?1 AND bank_account_id=?2 AND transaction_date BETWEEN ?3 AND ?4 AND is_reconciled=0 AND is_matched=0",params![org,account,start,end],|r|r.get(0)).map_err(err)?;
    Ok(Reconciliation {
        id,
        organization_id: org,
        bank_account_id: account,
        starts_on: date_from(start)?,
        ends_on: date_from(end)?,
        statement_ending_balance_minor: statement,
        ledger_ending_balance_minor: ledger,
        difference_minor: diff,
        status: if status == "completed" {
            ReconciliationStatus::Completed
        } else {
            ReconciliationStatus::Draft
        },
        matched_transaction_count: matched,
        unmatched_transaction_count: unmatched,
        notes,
    })
}
fn statement_balance(
    c: &Connection,
    a: &BankAccount,
    through: Option<&str>,
) -> Result<i64, BankingRepositoryError> {
    let limit = through.unwrap_or("9999-12-31");
    let explicit:Option<i64>=c.query_row("SELECT balance_minor FROM bank_transactions WHERE organization_id=?1 AND bank_account_id=?2 AND transaction_date<=?3 AND balance_minor IS NOT NULL ORDER BY transaction_date DESC,created_at DESC LIMIT 1",params![a.organization_id,a.id,limit],|r|r.get(0)).optional().map_err(err)?;
    if let Some(v) = explicit {
        return Ok(v);
    }
    let effect:i64=c.query_row("SELECT COALESCE(SUM(CASE WHEN ?4='credit_card' THEN CASE direction WHEN 'outflow' THEN amount_minor ELSE -amount_minor END ELSE CASE direction WHEN 'inflow' THEN amount_minor ELSE -amount_minor END END),0) FROM bank_transactions WHERE organization_id=?1 AND bank_account_id=?2 AND transaction_date BETWEEN ?5 AND ?3",params![a.organization_id,a.id,limit,a.account_type.as_str(),a.opening_balance_date.as_str()],|r|r.get(0)).map_err(err)?;
    Ok(a.opening_balance_minor + effect)
}
fn ledger_balance(
    c: &Connection,
    a: &BankAccount,
    through: Option<&str>,
) -> Result<i64, BankingRepositoryError> {
    let limit = through.unwrap_or("9999-12-31");
    let (debit,credit):(i64,i64)=c.query_row("SELECT COALESCE(SUM(jel.debit_minor),0),COALESCE(SUM(jel.credit_minor),0) FROM journal_entry_lines jel JOIN journal_entries je ON je.organization_id=jel.organization_id AND je.id=jel.journal_entry_id WHERE jel.organization_id=?1 AND jel.account_id=?2 AND je.status IN ('posted','reversed') AND je.entry_date<=?3",params![a.organization_id,a.ledger_account_id,limit],|r|Ok((r.get(0)?,r.get(1)?))).map_err(err)?;
    Ok(if a.account_type.is_liability() {
        credit - debit
    } else {
        debit - credit
    })
}
fn reconciled_balance(c: &Connection, a: &BankAccount) -> Result<i64, BankingRepositoryError> {
    let effect:i64=c.query_row("SELECT COALESCE(SUM(CASE WHEN ?3='credit_card' THEN CASE ri.direction WHEN 'outflow' THEN ri.amount_minor ELSE -ri.amount_minor END ELSE CASE ri.direction WHEN 'inflow' THEN ri.amount_minor ELSE -ri.amount_minor END END),0) FROM reconciliation_items ri JOIN reconciliations r ON r.organization_id=ri.organization_id AND r.id=ri.reconciliation_id WHERE r.organization_id=?1 AND r.bank_account_id=?2 AND r.status='completed'",params![a.organization_id,a.id,a.account_type.as_str()],|r|r.get(0)).map_err(err)?;
    Ok(a.opening_balance_minor + effect)
}
fn new_id_tx(
    tx: &rusqlite::Transaction<'_>,
    prefix: &str,
) -> Result<String, BankingRepositoryError> {
    tx.query_row(
        "SELECT ?1 || '_' || lower(hex(randomblob(16)))",
        [prefix],
        |r| r.get(0),
    )
    .map_err(err)
}
fn parse_account_type(v: &str) -> Result<AccountType, BankingRepositoryError> {
    match v {
        "asset" => Ok(AccountType::Asset),
        "liability" => Ok(AccountType::Liability),
        "equity" => Ok(AccountType::Equity),
        "income" => Ok(AccountType::Income),
        "cost" => Ok(AccountType::Cost),
        "expense" => Ok(AccountType::Expense),
        _ => Err(BankingRepositoryError::new("tipo de cuenta inválido")),
    }
}
fn parse_bank_account_type(v: &str) -> Result<BankAccountType, BankingRepositoryError> {
    match v {
        "checking" => Ok(BankAccountType::Checking),
        "savings" => Ok(BankAccountType::Savings),
        "credit_card" => Ok(BankAccountType::CreditCard),
        "cash" => Ok(BankAccountType::Cash),
        "other" => Ok(BankAccountType::Other),
        _ => Err(BankingRepositoryError::new(
            "tipo de cuenta financiera inválido",
        )),
    }
}
fn parse_direction(v: &str) -> Result<BankDirection, BankingRepositoryError> {
    match v {
        "inflow" => Ok(BankDirection::Inflow),
        "outflow" => Ok(BankDirection::Outflow),
        _ => Err(BankingRepositoryError::new("dirección bancaria inválida")),
    }
}
fn parse_source(v: &str) -> Result<BankTransactionSource, BankingRepositoryError> {
    match v {
        "import" => Ok(BankTransactionSource::Import),
        "manual" => Ok(BankTransactionSource::Manual),
        _ => Err(BankingRepositoryError::new("origen bancario inválido")),
    }
}
fn parse_bank_account_type_sql(v: &str) -> rusqlite::Result<BankAccountType> {
    parse_bank_account_type(v).map_err(sql_conv)
}
fn parse_direction_sql(v: &str) -> rusqlite::Result<BankDirection> {
    parse_direction(v).map_err(sql_conv)
}
fn parse_source_sql(v: &str) -> rusqlite::Result<BankTransactionSource> {
    parse_source(v).map_err(sql_conv)
}
fn date_from(v: String) -> Result<AccountingDate, BankingRepositoryError> {
    AccountingDate::parse(v.clone())
        .map_err(|e| BankingRepositoryError::new(format!("fecha inválida {v}: {e}")))
}
fn date_from_sql(v: String) -> rusqlite::Result<AccountingDate> {
    AccountingDate::parse(v.clone()).map_err(|e| {
        rusqlite::Error::FromSqlConversionFailure(0, rusqlite::types::Type::Text, Box::new(e))
    })
}
fn collect<T, F>(rows: rusqlite::MappedRows<'_, F>) -> Result<Vec<T>, BankingRepositoryError>
where
    F: FnMut(&rusqlite::Row<'_>) -> rusqlite::Result<T>,
{
    rows.collect::<Result<Vec<_>, _>>().map_err(err)
}
fn err(e: impl std::fmt::Display) -> BankingRepositoryError {
    BankingRepositoryError::new(e.to_string())
}
fn sql_conv(e: BankingRepositoryError) -> rusqlite::Error {
    rusqlite::Error::FromSqlConversionFailure(
        0,
        rusqlite::types::Type::Text,
        Box::new(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            e.to_string(),
        )),
    )
}
