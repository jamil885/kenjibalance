use std::collections::HashMap;
use std::path::PathBuf;

use ledgeria_accounting_application::{
    AccountingRepository, ChartAccountTemplate, CreateAccountCommand, CreatePeriodCommand,
    LedgerQuery, ReportRange, RepositoryError, UpdateAccountCommand,
};
use ledgeria_accounting_domain::{
    Account, AccountType, AccountingDate, AccountingPeriod, EntryKind, EntryStatus,
    GeneralLedgerReport, GeneralLedgerRow, JournalEntry, JournalEntryLine, NormalBalance,
    PeriodStatus, TrialBalanceRow,
};
use rusqlite::{Connection, OptionalExtension, TransactionBehavior, params};

use crate::open_configured;

#[derive(Debug, Clone)]
pub struct SqliteAccountingRepository {
    path: PathBuf,
}

impl SqliteAccountingRepository {
    pub fn new(path: PathBuf) -> Self {
        Self { path }
    }

    fn connection(&self) -> Result<Connection, RepositoryError> {
        open_configured(&self.path).map_err(repo_error)
    }
}

impl AccountingRepository for SqliteAccountingRepository {
    fn new_id(&self, prefix: &str) -> Result<String, RepositoryError> {
        if prefix.trim().is_empty() {
            return Err(RepositoryError::new("prefijo de identificador vacío"));
        }
        let connection = self.connection()?;
        let random_hex: String = connection
            .query_row("SELECT lower(hex(randomblob(16)))", [], |row| row.get(0))
            .map_err(repo_error)?;
        Ok(format!("{prefix}_{random_hex}"))
    }

    fn organization_base_currency(&self, organization_id: &str) -> Result<String, RepositoryError> {
        self.connection()?
            .query_row(
                "SELECT base_currency FROM organizations WHERE id = ?1",
                params![organization_id],
                |row| row.get(0),
            )
            .map_err(repo_error)
    }

    fn create_account(&self, command: CreateAccountCommand) -> Result<Account, RepositoryError> {
        let id = self.new_id("acc")?;
        let connection = self.connection()?;
        connection
            .execute(
                "INSERT INTO accounts(\n\
                    id, organization_id, code, name, parent_account_id, account_type,\n\
                    normal_balance, is_postable, is_active\n\
                 ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, 1)",
                params![
                    id,
                    command.organization_id,
                    command.code.trim(),
                    command.name.trim(),
                    command.parent_account_id,
                    command.account_type.as_str(),
                    command.normal_balance.as_str(),
                    bool_to_int(command.is_postable),
                ],
            )
            .map_err(repo_error)?;
        load_account(&connection, &command.organization_id, &id)
    }

    fn list_accounts(&self, organization_id: &str) -> Result<Vec<Account>, RepositoryError> {
        let connection = self.connection()?;
        let mut statement = connection
            .prepare(
                "SELECT id, organization_id, code, name, parent_account_id, account_type,\n\
                        normal_balance, is_postable, is_active\n\
                   FROM accounts\n\
                  WHERE organization_id = ?1\n\
                  ORDER BY code COLLATE NOCASE, name COLLATE NOCASE",
            )
            .map_err(repo_error)?;
        let rows = statement
            .query_map(params![organization_id], account_raw_from_row)
            .map_err(repo_error)?;
        rows.map(|row| row.map_err(repo_error).and_then(account_from_raw))
            .collect()
    }

    fn update_account(&self, command: UpdateAccountCommand) -> Result<Account, RepositoryError> {
        let connection = self.connection()?;
        let changed = connection
            .execute(
                "UPDATE accounts SET code = ?1, name = ?2, parent_account_id = ?3, account_type = ?4,\n\
                    normal_balance = ?5, is_postable = ?6, is_active = ?7\n\
                  WHERE organization_id = ?8 AND id = ?9",
                params![
                    command.code.trim(),
                    command.name.trim(),
                    command.parent_account_id,
                    command.account_type.as_str(),
                    command.normal_balance.as_str(),
                    bool_to_int(command.is_postable),
                    bool_to_int(command.is_active),
                    command.organization_id,
                    command.account_id,
                ],
            )
            .map_err(repo_error)?;
        if changed != 1 {
            return Err(RepositoryError::new("cuenta no encontrada"));
        }
        load_account(&connection, &command.organization_id, &command.account_id)
    }

    fn account_has_history(
        &self,
        organization_id: &str,
        account_id: &str,
    ) -> Result<bool, RepositoryError> {
        let connection = self.connection()?;
        let count: i64 = connection
            .query_row(
                "SELECT COUNT(*) FROM journal_entry_lines WHERE organization_id = ?1 AND account_id = ?2",
                params![organization_id, account_id],
                |row| row.get(0),
            )
            .map_err(repo_error)?;
        Ok(count > 0)
    }

    fn seed_chart(
        &self,
        organization_id: &str,
        template: &[ChartAccountTemplate],
    ) -> Result<Vec<Account>, RepositoryError> {
        let mut connection = self.connection()?;
        let transaction = connection.transaction().map_err(repo_error)?;
        let existing: i64 = transaction
            .query_row(
                "SELECT COUNT(*) FROM accounts WHERE organization_id = ?1",
                params![organization_id],
                |row| row.get(0),
            )
            .map_err(repo_error)?;
        if existing != 0 {
            return Err(RepositoryError::new("el catálogo no está vacío"));
        }

        let mut ids_by_code: HashMap<&str, String> = HashMap::new();
        for item in template {
            let random_hex: String = transaction
                .query_row("SELECT lower(hex(randomblob(16)))", [], |row| row.get(0))
                .map_err(repo_error)?;
            let id = format!("acc_{random_hex}");
            let parent_id = match item.parent_code {
                Some(code) => Some(ids_by_code.get(code).cloned().ok_or_else(|| {
                    RepositoryError::new(format!(
                        "cuenta padre {code} no fue creada antes que su hija"
                    ))
                })?),
                None => None,
            };
            transaction
                .execute(
                    "INSERT INTO accounts(id, organization_id, code, name, parent_account_id, account_type, normal_balance, is_postable, is_active)\n\
                     VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, 1)",
                    params![
                        id, organization_id, item.code, item.name, parent_id, item.account_type.as_str(),
                        item.normal_balance.as_str(), bool_to_int(item.is_postable),
                    ],
                )
                .map_err(repo_error)?;
            ids_by_code.insert(item.code, id);
        }
        transaction.commit().map_err(repo_error)?;
        self.list_accounts(organization_id)
    }

    fn create_period(
        &self,
        command: CreatePeriodCommand,
    ) -> Result<AccountingPeriod, RepositoryError> {
        let id = self.new_id("period")?;
        let connection = self.connection()?;
        connection
            .execute(
                "INSERT INTO accounting_periods(id, organization_id, name, starts_on, ends_on, status)\n\
                 VALUES (?1, ?2, ?3, ?4, ?5, 'open')",
                params![
                    id,
                    command.organization_id,
                    command.name.trim(),
                    command.starts_on,
                    command.ends_on,
                ],
            )
            .map_err(repo_error)?;
        load_period(&connection, &command.organization_id, &id)
    }

    fn list_periods(
        &self,
        organization_id: &str,
    ) -> Result<Vec<AccountingPeriod>, RepositoryError> {
        let connection = self.connection()?;
        let mut statement = connection
            .prepare(
                "SELECT id, organization_id, name, starts_on, ends_on, status\n\
                   FROM accounting_periods\n\
                  WHERE organization_id = ?1\n\
                  ORDER BY starts_on DESC, ends_on DESC",
            )
            .map_err(repo_error)?;
        let rows = statement
            .query_map(params![organization_id], period_raw_from_row)
            .map_err(repo_error)?;
        rows.map(|row| row.map_err(repo_error).and_then(period_from_raw))
            .collect()
    }

    fn set_period_status(
        &self,
        organization_id: &str,
        period_id: &str,
        status: PeriodStatus,
    ) -> Result<AccountingPeriod, RepositoryError> {
        let connection = self.connection()?;
        let changed = connection
            .execute(
                "UPDATE accounting_periods\n\
                    SET status = ?1,\n\
                        closed_at = CASE WHEN ?1 = 'closed' THEN COALESCE(closed_at, strftime('%Y-%m-%dT%H:%M:%fZ', 'now')) ELSE closed_at END\n\
                  WHERE organization_id = ?2 AND id = ?3",
                params![status.as_str(), organization_id, period_id],
            )
            .map_err(repo_error)?;
        if changed != 1 {
            return Err(RepositoryError::new("período no encontrado"));
        }
        load_period(&connection, organization_id, period_id)
    }

    fn find_period_for_date(
        &self,
        organization_id: &str,
        date: &str,
    ) -> Result<AccountingPeriod, RepositoryError> {
        let connection = self.connection()?;
        let raw = connection
            .query_row(
                "SELECT id, organization_id, name, starts_on, ends_on, status\n\
                   FROM accounting_periods\n\
                  WHERE organization_id = ?1 AND starts_on <= ?2 AND ?2 <= ends_on\n\
                  LIMIT 1",
                params![organization_id, date],
                period_raw_from_row,
            )
            .optional()
            .map_err(repo_error)?
            .ok_or_else(|| {
                RepositoryError::new("no existe un período contable para la fecha indicada")
            })?;
        period_from_raw(raw)
    }

    fn save_draft(&self, entry: &JournalEntry) -> Result<JournalEntry, RepositoryError> {
        entry
            .validate_draft()
            .map_err(|error| RepositoryError::new(error.to_string()))?;
        let mut connection = self.connection()?;
        let transaction = connection.transaction().map_err(repo_error)?;
        insert_entry_draft(&transaction, entry)?;
        insert_lines(&transaction, entry)?;
        transaction.commit().map_err(repo_error)?;
        self.load_entry(&entry.organization_id, &entry.id)
    }

    fn load_entry(
        &self,
        organization_id: &str,
        entry_id: &str,
    ) -> Result<JournalEntry, RepositoryError> {
        let connection = self.connection()?;
        load_journal_entry(&connection, organization_id, entry_id)
    }

    fn accounts_for_entry(&self, entry_id: &str) -> Result<Vec<Account>, RepositoryError> {
        let connection = self.connection()?;
        let mut statement = connection
            .prepare(
                "SELECT DISTINCT a.id, a.organization_id, a.code, a.name, a.parent_account_id,\n\
                        a.account_type, a.normal_balance, a.is_postable, a.is_active\n\
                   FROM journal_entry_lines l\n\
                   JOIN accounts a ON a.id = l.account_id AND a.organization_id = l.organization_id\n\
                  WHERE l.journal_entry_id = ?1\n\
                  ORDER BY a.code COLLATE NOCASE",
            )
            .map_err(repo_error)?;
        let rows = statement
            .query_map(params![entry_id], account_raw_from_row)
            .map_err(repo_error)?;
        rows.map(|row| row.map_err(repo_error).and_then(account_from_raw))
            .collect()
    }

    fn list_drafts(&self, organization_id: &str) -> Result<Vec<JournalEntry>, RepositoryError> {
        let connection = self.connection()?;
        let mut statement = connection
            .prepare(
                "SELECT id FROM journal_entries WHERE organization_id = ?1 AND status = 'draft' ORDER BY entry_date, created_at",
            )
            .map_err(repo_error)?;
        let ids = statement
            .query_map(params![organization_id], |row| row.get::<_, String>(0))
            .map_err(repo_error)?
            .collect::<Result<Vec<_>, _>>()
            .map_err(repo_error)?;
        ids.iter()
            .map(|id| load_journal_entry(&connection, organization_id, id))
            .collect()
    }

    fn post_draft(
        &self,
        organization_id: &str,
        entry_id: &str,
    ) -> Result<JournalEntry, RepositoryError> {
        let mut connection = self.connection()?;
        let transaction = connection
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(repo_error)?;
        let entry_number = take_next_entry_number(&transaction, organization_id)?;
        let changed = transaction
            .execute(
                "UPDATE journal_entries\n\
                    SET entry_number = ?1, status = 'posted',\n\
                        posted_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),\n\
                        updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')\n\
                  WHERE organization_id = ?2 AND id = ?3 AND status = 'draft'",
                params![entry_number, organization_id, entry_id],
            )
            .map_err(repo_error)?;
        if changed != 1 {
            return Err(RepositoryError::new(
                "el asiento no existe o ya no está en borrador",
            ));
        }
        transaction.commit().map_err(repo_error)?;
        self.load_entry(organization_id, entry_id)
    }

    fn delete_draft(&self, organization_id: &str, entry_id: &str) -> Result<(), RepositoryError> {
        let connection = self.connection()?;
        let changed = connection
            .execute(
                "DELETE FROM journal_entries WHERE organization_id = ?1 AND id = ?2 AND status = 'draft'",
                params![organization_id, entry_id],
            )
            .map_err(repo_error)?;
        if changed != 1 {
            return Err(RepositoryError::new(
                "el borrador no existe o ya fue contabilizado",
            ));
        }
        Ok(())
    }

    fn commit_reversal(
        &self,
        original_entry_id: &str,
        reversal: &JournalEntry,
    ) -> Result<JournalEntry, RepositoryError> {
        reversal
            .validate_draft()
            .map_err(|error| RepositoryError::new(error.to_string()))?;
        let mut connection = self.connection()?;
        let transaction = connection
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(repo_error)?;

        let original_status: Option<String> = transaction
            .query_row(
                "SELECT status FROM journal_entries WHERE id = ?1 AND organization_id = ?2",
                params![original_entry_id, reversal.organization_id],
                |row| row.get(0),
            )
            .optional()
            .map_err(repo_error)?;
        if original_status.as_deref() != Some("posted") {
            return Err(RepositoryError::new(
                "el asiento original no está disponible para reversión",
            ));
        }

        insert_entry_draft(&transaction, reversal)?;
        insert_lines(&transaction, reversal)?;
        let entry_number = take_next_entry_number(&transaction, &reversal.organization_id)?;
        transaction
            .execute(
                "UPDATE journal_entries\n\
                    SET entry_number = ?1, status = 'posted',\n\
                        posted_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),\n\
                        updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')\n\
                  WHERE id = ?2 AND status = 'draft'",
                params![entry_number, reversal.id],
            )
            .map_err(repo_error)?;
        transaction
            .execute(
                "UPDATE journal_entries\n\
                    SET status = 'reversed',\n\
                        reversed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),\n\
                        updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')\n\
                  WHERE id = ?1 AND status = 'posted'",
                params![original_entry_id],
            )
            .map_err(repo_error)?;
        transaction.commit().map_err(repo_error)?;
        self.load_entry(&reversal.organization_id, &reversal.id)
    }

    fn list_journal(&self, range: &ReportRange) -> Result<Vec<JournalEntry>, RepositoryError> {
        let connection = self.connection()?;
        let mut statement = connection
            .prepare(
                "SELECT id FROM journal_entries\n\
                  WHERE organization_id = ?1\n\
                    AND status IN ('posted', 'reversed')\n\
                    AND entry_date BETWEEN ?2 AND ?3\n\
                  ORDER BY entry_date, entry_number",
            )
            .map_err(repo_error)?;
        let ids = statement
            .query_map(
                params![range.organization_id, range.from_date, range.to_date],
                |row| row.get::<_, String>(0),
            )
            .map_err(repo_error)?
            .collect::<Result<Vec<_>, _>>()
            .map_err(repo_error)?;
        ids.iter()
            .map(|id| load_journal_entry(&connection, &range.organization_id, id))
            .collect()
    }

    fn trial_balance(&self, range: &ReportRange) -> Result<Vec<TrialBalanceRow>, RepositoryError> {
        let connection = self.connection()?;
        let mut statement = connection
            .prepare(
                "SELECT a.id, a.code, a.name, a.normal_balance,\n\
                        SUM(l.debit_minor) AS debit_minor,\n\
                        SUM(l.credit_minor) AS credit_minor\n\
                   FROM journal_entry_lines l\n\
                   JOIN journal_entries e ON e.id = l.journal_entry_id AND e.organization_id = l.organization_id\n\
                   JOIN accounts a ON a.id = l.account_id AND a.organization_id = l.organization_id\n\
                  WHERE e.organization_id = ?1\n\
                    AND e.status IN ('posted', 'reversed')\n\
                    AND e.entry_date BETWEEN ?2 AND ?3\n\
                  GROUP BY a.id, a.code, a.name, a.normal_balance\n\
                  ORDER BY a.code COLLATE NOCASE",
            )
            .map_err(repo_error)?;
        let rows = statement
            .query_map(
                params![range.organization_id, range.from_date, range.to_date],
                |row| {
                    Ok((
                        row.get::<_, String>(0)?,
                        row.get::<_, String>(1)?,
                        row.get::<_, String>(2)?,
                        row.get::<_, String>(3)?,
                        row.get::<_, i64>(4)?,
                        row.get::<_, i64>(5)?,
                    ))
                },
            )
            .map_err(repo_error)?;
        let mut result = Vec::new();
        for row in rows {
            let (account_id, account_code, account_name, normal_balance, debit_minor, credit_minor) =
                row.map_err(repo_error)?;
            let balance_minor = match normal_balance.as_str() {
                "debit" => debit_minor - credit_minor,
                "credit" => credit_minor - debit_minor,
                _ => {
                    return Err(RepositoryError::new(
                        "naturaleza contable inválida en base de datos",
                    ));
                }
            };
            result.push(TrialBalanceRow {
                account_id,
                account_code,
                account_name,
                debit_minor,
                credit_minor,
                balance_minor,
            });
        }
        Ok(result)
    }

    fn general_ledger(&self, query: &LedgerQuery) -> Result<GeneralLedgerReport, RepositoryError> {
        let connection = self.connection()?;
        let normal_balance: String = connection
            .query_row(
                "SELECT normal_balance FROM accounts WHERE organization_id = ?1 AND id = ?2",
                params![query.organization_id, query.account_id],
                |row| row.get(0),
            )
            .map_err(repo_error)?;
        let sign = if normal_balance == "debit" {
            1_i64
        } else if normal_balance == "credit" {
            -1_i64
        } else {
            return Err(RepositoryError::new(
                "naturaleza contable inválida en base de datos",
            ));
        };

        let opening_raw: i64 = connection
            .query_row(
                "SELECT COALESCE(SUM(l.debit_minor - l.credit_minor), 0)\n\
                   FROM journal_entry_lines l\n\
                   JOIN journal_entries e ON e.id = l.journal_entry_id AND e.organization_id = l.organization_id\n\
                  WHERE e.organization_id = ?1 AND l.account_id = ?2\n\
                    AND e.status IN ('posted', 'reversed') AND e.entry_date < ?3",
                params![query.organization_id, query.account_id, query.from_date],
                |row| row.get(0),
            )
            .map_err(repo_error)?;
        let opening_balance_minor = opening_raw * sign;
        let mut running = opening_balance_minor;

        let mut statement = connection
            .prepare(
                "SELECT e.id, e.entry_number, e.entry_date, e.description, l.description,\n\
                        l.debit_minor, l.credit_minor\n\
                   FROM journal_entry_lines l\n\
                   JOIN journal_entries e ON e.id = l.journal_entry_id AND e.organization_id = l.organization_id\n\
                  WHERE e.organization_id = ?1 AND l.account_id = ?2\n\
                    AND e.status IN ('posted', 'reversed')\n\
                    AND e.entry_date BETWEEN ?3 AND ?4\n\
                  ORDER BY e.entry_date, e.entry_number, l.sequence",
            )
            .map_err(repo_error)?;
        let rows = statement
            .query_map(
                params![
                    query.organization_id,
                    query.account_id,
                    query.from_date,
                    query.to_date
                ],
                |row| {
                    Ok((
                        row.get::<_, String>(0)?,
                        row.get::<_, i64>(1)?,
                        row.get::<_, String>(2)?,
                        row.get::<_, String>(3)?,
                        row.get::<_, Option<String>>(4)?,
                        row.get::<_, i64>(5)?,
                        row.get::<_, i64>(6)?,
                    ))
                },
            )
            .map_err(repo_error)?;
        let mut result = Vec::new();
        for row in rows {
            let (
                entry_id,
                entry_number,
                date,
                description,
                line_description,
                debit_minor,
                credit_minor,
            ) = row.map_err(repo_error)?;
            running += (debit_minor - credit_minor) * sign;
            result.push(GeneralLedgerRow {
                entry_id,
                entry_number,
                date,
                description,
                line_description,
                debit_minor,
                credit_minor,
                running_balance_minor: running,
            });
        }
        Ok(GeneralLedgerReport {
            opening_balance_minor,
            closing_balance_minor: running,
            rows: result,
        })
    }
}

pub(crate) fn insert_entry_draft(
    connection: &Connection,
    entry: &JournalEntry,
) -> Result<(), RepositoryError> {
    connection
        .execute(
            "INSERT INTO journal_entries(\n\
                id, organization_id, accounting_period_id, entry_date, description, entry_kind,\n\
                status, base_currency, reversal_of_entry_id, created_by\n\
             ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, 'draft', ?7, ?8, ?9)",
            params![
                entry.id,
                entry.organization_id,
                entry.period_id,
                entry.date.as_str(),
                entry.description.trim(),
                entry.kind.as_str(),
                entry.base_currency,
                entry.reversal_of_entry_id,
                entry.created_by,
            ],
        )
        .map_err(repo_error)?;
    Ok(())
}

pub(crate) fn insert_lines(
    connection: &Connection,
    entry: &JournalEntry,
) -> Result<(), RepositoryError> {
    for (index, line) in entry.lines.iter().enumerate() {
        connection
            .execute(
                "INSERT INTO journal_entry_lines(\n\
                    id, organization_id, journal_entry_id, account_id, sequence, description,\n\
                    debit_minor, credit_minor, currency_code\n\
                 ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9)",
                params![
                    line.id,
                    entry.organization_id,
                    entry.id,
                    line.account_id,
                    (index + 1) as i64,
                    line.description,
                    line.debit_minor,
                    line.credit_minor,
                    line.currency_code,
                ],
            )
            .map_err(repo_error)?;
    }
    Ok(())
}

pub(crate) fn take_next_entry_number(
    connection: &Connection,
    organization_id: &str,
) -> Result<i64, RepositoryError> {
    connection
        .execute(
            "INSERT INTO journal_sequences(organization_id, next_number) VALUES (?1, 1)\n\
             ON CONFLICT(organization_id) DO NOTHING",
            params![organization_id],
        )
        .map_err(repo_error)?;
    let number: i64 = connection
        .query_row(
            "SELECT next_number FROM journal_sequences WHERE organization_id = ?1",
            params![organization_id],
            |row| row.get(0),
        )
        .map_err(repo_error)?;
    connection
        .execute(
            "UPDATE journal_sequences SET next_number = next_number + 1 WHERE organization_id = ?1",
            params![organization_id],
        )
        .map_err(repo_error)?;
    Ok(number)
}

type AccountRaw = (
    String,
    String,
    String,
    String,
    Option<String>,
    String,
    String,
    i64,
    i64,
);

fn account_raw_from_row(row: &rusqlite::Row<'_>) -> rusqlite::Result<AccountRaw> {
    Ok((
        row.get(0)?,
        row.get(1)?,
        row.get(2)?,
        row.get(3)?,
        row.get(4)?,
        row.get(5)?,
        row.get(6)?,
        row.get(7)?,
        row.get(8)?,
    ))
}

fn account_from_raw(raw: AccountRaw) -> Result<Account, RepositoryError> {
    Ok(Account {
        id: raw.0,
        organization_id: raw.1,
        code: raw.2,
        name: raw.3,
        parent_account_id: raw.4,
        account_type: parse_account_type(&raw.5)?,
        normal_balance: parse_normal_balance(&raw.6)?,
        is_postable: raw.7 != 0,
        is_active: raw.8 != 0,
    })
}

fn load_account(
    connection: &Connection,
    organization_id: &str,
    account_id: &str,
) -> Result<Account, RepositoryError> {
    let raw = connection
        .query_row(
            "SELECT id, organization_id, code, name, parent_account_id, account_type,\n\
                    normal_balance, is_postable, is_active\n\
               FROM accounts WHERE organization_id = ?1 AND id = ?2",
            params![organization_id, account_id],
            account_raw_from_row,
        )
        .map_err(repo_error)?;
    account_from_raw(raw)
}

type PeriodRaw = (String, String, String, String, String, String);

fn period_raw_from_row(row: &rusqlite::Row<'_>) -> rusqlite::Result<PeriodRaw> {
    Ok((
        row.get(0)?,
        row.get(1)?,
        row.get(2)?,
        row.get(3)?,
        row.get(4)?,
        row.get(5)?,
    ))
}

fn period_from_raw(raw: PeriodRaw) -> Result<AccountingPeriod, RepositoryError> {
    Ok(AccountingPeriod {
        id: raw.0,
        organization_id: raw.1,
        name: raw.2,
        starts_on: AccountingDate::parse(raw.3)
            .map_err(|error| RepositoryError::new(error.to_string()))?,
        ends_on: AccountingDate::parse(raw.4)
            .map_err(|error| RepositoryError::new(error.to_string()))?,
        status: parse_period_status(&raw.5)?,
    })
}

fn load_period(
    connection: &Connection,
    organization_id: &str,
    period_id: &str,
) -> Result<AccountingPeriod, RepositoryError> {
    let raw = connection
        .query_row(
            "SELECT id, organization_id, name, starts_on, ends_on, status\n\
               FROM accounting_periods WHERE organization_id = ?1 AND id = ?2",
            params![organization_id, period_id],
            period_raw_from_row,
        )
        .map_err(repo_error)?;
    period_from_raw(raw)
}

#[derive(Debug)]
struct EntryRaw {
    id: String,
    organization_id: String,
    period_id: String,
    entry_number: Option<i64>,
    date: String,
    description: String,
    kind: String,
    status: String,
    base_currency: String,
    reversal_of_entry_id: Option<String>,
    created_by: String,
}

fn load_journal_entry(
    connection: &Connection,
    organization_id: &str,
    entry_id: &str,
) -> Result<JournalEntry, RepositoryError> {
    let raw = connection
        .query_row(
            "SELECT id, organization_id, accounting_period_id, entry_number, entry_date, description,\n\
                    entry_kind, status, base_currency, reversal_of_entry_id, created_by\n\
               FROM journal_entries WHERE organization_id = ?1 AND id = ?2",
            params![organization_id, entry_id],
            |row| {
                Ok(EntryRaw {
                    id: row.get(0)?,
                    organization_id: row.get(1)?,
                    period_id: row.get(2)?,
                    entry_number: row.get(3)?,
                    date: row.get(4)?,
                    description: row.get(5)?,
                    kind: row.get(6)?,
                    status: row.get(7)?,
                    base_currency: row.get(8)?,
                    reversal_of_entry_id: row.get(9)?,
                    created_by: row.get(10)?,
                })
            },
        )
        .map_err(repo_error)?;

    let mut statement = connection
        .prepare(
            "SELECT id, account_id, description, debit_minor, credit_minor, currency_code\n\
               FROM journal_entry_lines WHERE journal_entry_id = ?1 ORDER BY sequence",
        )
        .map_err(repo_error)?;
    let lines = statement
        .query_map(params![entry_id], |row| {
            Ok(JournalEntryLine {
                id: row.get(0)?,
                account_id: row.get(1)?,
                description: row.get(2)?,
                debit_minor: row.get(3)?,
                credit_minor: row.get(4)?,
                currency_code: row.get(5)?,
            })
        })
        .map_err(repo_error)?
        .collect::<Result<Vec<_>, _>>()
        .map_err(repo_error)?;

    Ok(JournalEntry {
        id: raw.id,
        organization_id: raw.organization_id,
        period_id: raw.period_id,
        entry_number: raw.entry_number,
        date: AccountingDate::parse(raw.date)
            .map_err(|error| RepositoryError::new(error.to_string()))?,
        description: raw.description,
        kind: parse_entry_kind(&raw.kind)?,
        status: parse_entry_status(&raw.status)?,
        base_currency: raw.base_currency,
        reversal_of_entry_id: raw.reversal_of_entry_id,
        created_by: raw.created_by,
        lines,
    })
}

fn parse_account_type(value: &str) -> Result<AccountType, RepositoryError> {
    match value {
        "asset" => Ok(AccountType::Asset),
        "liability" => Ok(AccountType::Liability),
        "equity" => Ok(AccountType::Equity),
        "income" => Ok(AccountType::Income),
        "cost" => Ok(AccountType::Cost),
        "expense" => Ok(AccountType::Expense),
        _ => Err(RepositoryError::new(format!(
            "tipo de cuenta inválido: {value}"
        ))),
    }
}

fn parse_normal_balance(value: &str) -> Result<NormalBalance, RepositoryError> {
    match value {
        "debit" => Ok(NormalBalance::Debit),
        "credit" => Ok(NormalBalance::Credit),
        _ => Err(RepositoryError::new(format!(
            "naturaleza de cuenta inválida: {value}"
        ))),
    }
}

fn parse_period_status(value: &str) -> Result<PeriodStatus, RepositoryError> {
    match value {
        "open" => Ok(PeriodStatus::Open),
        "adjustment_only" => Ok(PeriodStatus::AdjustmentOnly),
        "closed" => Ok(PeriodStatus::Closed),
        _ => Err(RepositoryError::new(format!(
            "estado de período inválido: {value}"
        ))),
    }
}

fn parse_entry_kind(value: &str) -> Result<EntryKind, RepositoryError> {
    match value {
        "ordinary" => Ok(EntryKind::Ordinary),
        "adjustment" => Ok(EntryKind::Adjustment),
        "reversal" => Ok(EntryKind::Reversal),
        "opening" => Ok(EntryKind::Opening),
        "closing" => Ok(EntryKind::Closing),
        _ => Err(RepositoryError::new(format!(
            "tipo de asiento inválido: {value}"
        ))),
    }
}

fn parse_entry_status(value: &str) -> Result<EntryStatus, RepositoryError> {
    match value {
        "draft" => Ok(EntryStatus::Draft),
        "posted" => Ok(EntryStatus::Posted),
        "reversed" => Ok(EntryStatus::Reversed),
        _ => Err(RepositoryError::new(format!(
            "estado de asiento inválido: {value}"
        ))),
    }
}

fn bool_to_int(value: bool) -> i64 {
    if value { 1 } else { 0 }
}

fn repo_error(error: impl std::fmt::Display) -> RepositoryError {
    RepositoryError::new(error.to_string())
}
