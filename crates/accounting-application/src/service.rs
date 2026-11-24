use ledgeria_accounting_domain::{
    Account, AccountingDate, AccountingError, AccountingPeriod, GeneralLedgerReport, JournalEntry,
    PeriodStatus, TrialBalanceRow,
};
use thiserror::Error;

use crate::{
    AccountingRepository, ChangePeriodStatusCommand, ChartAccountTemplate, CreateAccountCommand,
    CreateJournalEntryCommand, CreatePeriodCommand, LedgerQuery, ReportRange, RepositoryError,
    ReverseJournalEntryCommand, UpdateAccountCommand, build_line,
};

#[derive(Debug, Error)]
pub enum AccountingApplicationError {
    #[error(transparent)]
    Domain(#[from] AccountingError),
    #[error(transparent)]
    Repository(#[from] RepositoryError),
    #[error("el período se superpone con un período existente")]
    OverlappingPeriod,
    #[error("la cuenta padre no pertenece a la misma organización")]
    InvalidParentAccount,
    #[error("la cuenta padre debe pertenecer al mismo tipo contable")]
    ParentAccountTypeMismatch,
    #[error("no se puede cambiar tipo o naturaleza de una cuenta con movimientos históricos")]
    HistoricalAccountClassificationImmutable,
    #[error("el catálogo inicial solo puede cargarse cuando no existen cuentas")]
    ChartNotEmpty,
}

pub struct AccountingService<R> {
    repository: R,
}

impl<R: AccountingRepository> AccountingService<R> {
    pub fn new(repository: R) -> Self {
        Self { repository }
    }

    pub fn create_account(
        &self,
        command: CreateAccountCommand,
    ) -> Result<Account, AccountingApplicationError> {
        if let Some(parent_id) = command.parent_account_id.as_deref() {
            let accounts = self.repository.list_accounts(&command.organization_id)?;
            let parent = accounts
                .iter()
                .find(|account| account.id == parent_id)
                .ok_or(AccountingApplicationError::InvalidParentAccount)?;
            if parent.account_type != command.account_type {
                return Err(AccountingApplicationError::ParentAccountTypeMismatch);
            }
        }
        let account = self.repository.create_account(command)?;
        account.validate()?;
        Ok(account)
    }

    pub fn list_accounts(
        &self,
        organization_id: &str,
    ) -> Result<Vec<Account>, AccountingApplicationError> {
        Ok(self.repository.list_accounts(organization_id)?)
    }

    pub fn update_account(
        &self,
        command: UpdateAccountCommand,
    ) -> Result<Account, AccountingApplicationError> {
        if command.parent_account_id.as_deref() == Some(command.account_id.as_str()) {
            return Err(AccountingApplicationError::InvalidParentAccount);
        }
        let accounts = self.repository.list_accounts(&command.organization_id)?;
        let current = accounts
            .iter()
            .find(|account| account.id == command.account_id)
            .ok_or_else(|| RepositoryError::new("cuenta no encontrada"))?;
        if let Some(parent_id) = command.parent_account_id.as_deref() {
            let parent = accounts
                .iter()
                .find(|account| account.id == parent_id)
                .ok_or(AccountingApplicationError::InvalidParentAccount)?;
            if parent.account_type != command.account_type {
                return Err(AccountingApplicationError::ParentAccountTypeMismatch);
            }
        }
        if self
            .repository
            .account_has_history(&command.organization_id, &command.account_id)?
            && (current.account_type != command.account_type
                || current.normal_balance != command.normal_balance)
        {
            return Err(AccountingApplicationError::HistoricalAccountClassificationImmutable);
        }
        let account = self.repository.update_account(command)?;
        account.validate()?;
        Ok(account)
    }

    pub fn initialize_default_chart(
        &self,
        organization_id: &str,
    ) -> Result<Vec<Account>, AccountingApplicationError> {
        if !self.repository.list_accounts(organization_id)?.is_empty() {
            return Err(AccountingApplicationError::ChartNotEmpty);
        }
        Ok(self.repository.seed_chart(organization_id, DEFAULT_CHART)?)
    }

    pub fn create_period(
        &self,
        command: CreatePeriodCommand,
    ) -> Result<AccountingPeriod, AccountingApplicationError> {
        let starts_on = AccountingDate::parse(command.starts_on.clone())?;
        let ends_on = AccountingDate::parse(command.ends_on.clone())?;
        if starts_on > ends_on {
            return Err(AccountingError::InvalidPeriodRange.into());
        }
        let existing = self.repository.list_periods(&command.organization_id)?;
        if existing
            .iter()
            .any(|period| starts_on <= period.ends_on && period.starts_on <= ends_on)
        {
            return Err(AccountingApplicationError::OverlappingPeriod);
        }
        Ok(self.repository.create_period(command)?)
    }

    pub fn list_periods(
        &self,
        organization_id: &str,
    ) -> Result<Vec<AccountingPeriod>, AccountingApplicationError> {
        Ok(self.repository.list_periods(organization_id)?)
    }

    pub fn change_period_status(
        &self,
        command: ChangePeriodStatusCommand,
    ) -> Result<AccountingPeriod, AccountingApplicationError> {
        Ok(self.repository.set_period_status(
            &command.organization_id,
            &command.period_id,
            command.status,
        )?)
    }

    pub fn create_journal_entry(
        &self,
        command: CreateJournalEntryCommand,
    ) -> Result<JournalEntry, AccountingApplicationError> {
        let date = AccountingDate::parse(command.date)?;
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, date.as_str())?;
        let currency = self
            .repository
            .organization_base_currency(&command.organization_id)?;
        let entry_id = self.repository.new_id("je")?;
        let mut lines = Vec::with_capacity(command.lines.len());
        for input in command.lines {
            lines.push(build_line(self.repository.new_id("jel")?, &currency, input));
        }
        let entry = JournalEntry {
            id: entry_id,
            organization_id: command.organization_id,
            period_id: period.id,
            entry_number: None,
            date,
            description: command.description,
            kind: command.kind,
            status: ledgeria_accounting_domain::EntryStatus::Draft,
            base_currency: currency,
            reversal_of_entry_id: None,
            created_by: command.created_by,
            lines,
        };
        entry.validate_draft()?;
        Ok(self.repository.save_draft(&entry)?)
    }

    pub fn list_drafts(
        &self,
        organization_id: &str,
    ) -> Result<Vec<JournalEntry>, AccountingApplicationError> {
        Ok(self.repository.list_drafts(organization_id)?)
    }

    pub fn post_journal_entry(
        &self,
        organization_id: &str,
        entry_id: &str,
    ) -> Result<JournalEntry, AccountingApplicationError> {
        let entry = self.repository.load_entry(organization_id, entry_id)?;
        let periods = self.repository.list_periods(organization_id)?;
        let period = periods
            .iter()
            .find(|period| period.id == entry.period_id)
            .ok_or_else(|| RepositoryError::new("período del asiento no encontrado"))?;
        let accounts = self.repository.accounts_for_entry(entry_id)?;
        entry.validate_for_posting(period, &accounts)?;
        Ok(self.repository.post_draft(organization_id, entry_id)?)
    }

    pub fn delete_draft(
        &self,
        organization_id: &str,
        entry_id: &str,
    ) -> Result<(), AccountingApplicationError> {
        Ok(self.repository.delete_draft(organization_id, entry_id)?)
    }

    pub fn reverse_journal_entry(
        &self,
        command: ReverseJournalEntryCommand,
    ) -> Result<JournalEntry, AccountingApplicationError> {
        let original = self
            .repository
            .load_entry(&command.organization_id, &command.entry_id)?;
        let date = AccountingDate::parse(command.date)?;
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, date.as_str())?;
        let mut line_ids = Vec::with_capacity(original.lines.len());
        for _ in &original.lines {
            line_ids.push(self.repository.new_id("jel")?);
        }
        let reversal = original.reversed_copy(
            self.repository.new_id("je")?,
            line_ids,
            period.id.clone(),
            date,
            command.created_by,
            command.description,
        )?;
        let accounts = self.repository.accounts_for_entry(&original.id)?;
        reversal.validate_for_posting(&period, &accounts)?;
        Ok(self.repository.commit_reversal(&original.id, &reversal)?)
    }

    pub fn list_journal(
        &self,
        range: &ReportRange,
    ) -> Result<Vec<JournalEntry>, AccountingApplicationError> {
        validate_range(range)?;
        Ok(self.repository.list_journal(range)?)
    }

    pub fn trial_balance(
        &self,
        range: &ReportRange,
    ) -> Result<Vec<TrialBalanceRow>, AccountingApplicationError> {
        validate_range(range)?;
        Ok(self.repository.trial_balance(range)?)
    }

    pub fn general_ledger(
        &self,
        query: &LedgerQuery,
    ) -> Result<GeneralLedgerReport, AccountingApplicationError> {
        let range = ReportRange {
            organization_id: query.organization_id.clone(),
            from_date: query.from_date.clone(),
            to_date: query.to_date.clone(),
        };
        validate_range(&range)?;
        Ok(self.repository.general_ledger(query)?)
    }
}

const DEFAULT_CHART: &[ChartAccountTemplate] = &[
    chart(
        "1",
        "ACTIVOS",
        None,
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        false,
    ),
    chart(
        "1.1",
        "Activos corrientes",
        Some("1"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        false,
    ),
    chart(
        "1.1.01",
        "Caja",
        Some("1.1"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "1.1.02",
        "Bancos",
        Some("1.1"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "1.1.03",
        "Cuentas por cobrar",
        Some("1.1"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "1.1.04",
        "Inventarios",
        Some("1.1"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "1.1.05",
        "Otros activos corrientes",
        Some("1.1"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "1.2",
        "Activos no corrientes",
        Some("1"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        false,
    ),
    chart(
        "1.2.01",
        "Equipos informáticos",
        Some("1.2"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "1.2.02",
        "Equipos audiovisuales",
        Some("1.2"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "1.2.03",
        "Mobiliario",
        Some("1.2"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "1.2.04",
        "Vehículos",
        Some("1.2"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "1.2.05",
        "Otros activos fijos",
        Some("1.2"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "1.2.06",
        "Depreciación acumulada",
        Some("1.2"),
        ledgeria_accounting_domain::AccountType::Asset,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "2",
        "PASIVOS",
        None,
        ledgeria_accounting_domain::AccountType::Liability,
        ledgeria_accounting_domain::NormalBalance::Credit,
        false,
    ),
    chart(
        "2.1",
        "Pasivos corrientes",
        Some("2"),
        ledgeria_accounting_domain::AccountType::Liability,
        ledgeria_accounting_domain::NormalBalance::Credit,
        false,
    ),
    chart(
        "2.1.01",
        "Cuentas por pagar",
        Some("2.1"),
        ledgeria_accounting_domain::AccountType::Liability,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "2.1.02",
        "Tarjetas de crédito",
        Some("2.1"),
        ledgeria_accounting_domain::AccountType::Liability,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "2.1.03",
        "Impuestos por pagar",
        Some("2.1"),
        ledgeria_accounting_domain::AccountType::Liability,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "2.1.04",
        "Otros pasivos corrientes",
        Some("2.1"),
        ledgeria_accounting_domain::AccountType::Liability,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "2.2",
        "Pasivos no corrientes",
        Some("2"),
        ledgeria_accounting_domain::AccountType::Liability,
        ledgeria_accounting_domain::NormalBalance::Credit,
        false,
    ),
    chart(
        "2.2.01",
        "Préstamos",
        Some("2.2"),
        ledgeria_accounting_domain::AccountType::Liability,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "2.2.02",
        "Otros pasivos",
        Some("2.2"),
        ledgeria_accounting_domain::AccountType::Liability,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "3",
        "PATRIMONIO",
        None,
        ledgeria_accounting_domain::AccountType::Equity,
        ledgeria_accounting_domain::NormalBalance::Credit,
        false,
    ),
    chart(
        "3.1",
        "Capital",
        Some("3"),
        ledgeria_accounting_domain::AccountType::Equity,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "3.2",
        "Aportes",
        Some("3"),
        ledgeria_accounting_domain::AccountType::Equity,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "3.3",
        "Retiros",
        Some("3"),
        ledgeria_accounting_domain::AccountType::Equity,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "3.4",
        "Utilidades acumuladas",
        Some("3"),
        ledgeria_accounting_domain::AccountType::Equity,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "3.5",
        "Resultado del período",
        Some("3"),
        ledgeria_accounting_domain::AccountType::Equity,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "4",
        "INGRESOS",
        None,
        ledgeria_accounting_domain::AccountType::Income,
        ledgeria_accounting_domain::NormalBalance::Credit,
        false,
    ),
    chart(
        "4.1",
        "Servicios profesionales",
        Some("4"),
        ledgeria_accounting_domain::AccountType::Income,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "4.2",
        "Ventas",
        Some("4"),
        ledgeria_accounting_domain::AccountType::Income,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "4.3",
        "Otros ingresos",
        Some("4"),
        ledgeria_accounting_domain::AccountType::Income,
        ledgeria_accounting_domain::NormalBalance::Credit,
        true,
    ),
    chart(
        "5",
        "COSTOS",
        None,
        ledgeria_accounting_domain::AccountType::Cost,
        ledgeria_accounting_domain::NormalBalance::Debit,
        false,
    ),
    chart(
        "5.1",
        "Costos directos",
        Some("5"),
        ledgeria_accounting_domain::AccountType::Cost,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "5.2",
        "Materiales",
        Some("5"),
        ledgeria_accounting_domain::AccountType::Cost,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "5.3",
        "Subcontratación",
        Some("5"),
        ledgeria_accounting_domain::AccountType::Cost,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "5.4",
        "Otros costos",
        Some("5"),
        ledgeria_accounting_domain::AccountType::Cost,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "6",
        "GASTOS",
        None,
        ledgeria_accounting_domain::AccountType::Expense,
        ledgeria_accounting_domain::NormalBalance::Debit,
        false,
    ),
    chart(
        "6.1",
        "Administración",
        Some("6"),
        ledgeria_accounting_domain::AccountType::Expense,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "6.2",
        "Marketing",
        Some("6"),
        ledgeria_accounting_domain::AccountType::Expense,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "6.3",
        "Software",
        Some("6"),
        ledgeria_accounting_domain::AccountType::Expense,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "6.4",
        "Transporte",
        Some("6"),
        ledgeria_accounting_domain::AccountType::Expense,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "6.5",
        "Telecomunicaciones",
        Some("6"),
        ledgeria_accounting_domain::AccountType::Expense,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "6.6",
        "Servicios profesionales",
        Some("6"),
        ledgeria_accounting_domain::AccountType::Expense,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "6.7",
        "Depreciación",
        Some("6"),
        ledgeria_accounting_domain::AccountType::Expense,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
    chart(
        "6.8",
        "Otros gastos",
        Some("6"),
        ledgeria_accounting_domain::AccountType::Expense,
        ledgeria_accounting_domain::NormalBalance::Debit,
        true,
    ),
];

const fn chart(
    code: &'static str,
    name: &'static str,
    parent_code: Option<&'static str>,
    account_type: ledgeria_accounting_domain::AccountType,
    normal_balance: ledgeria_accounting_domain::NormalBalance,
    is_postable: bool,
) -> ChartAccountTemplate {
    ChartAccountTemplate {
        code,
        name,
        parent_code,
        account_type,
        normal_balance,
        is_postable,
    }
}

fn validate_range(range: &ReportRange) -> Result<(), AccountingApplicationError> {
    let from = AccountingDate::parse(range.from_date.clone())?;
    let to = AccountingDate::parse(range.to_date.clone())?;
    if from > to {
        return Err(AccountingError::InvalidPeriodRange.into());
    }
    Ok(())
}

#[allow(dead_code)]
fn _status_marker(status: PeriodStatus) -> &'static str {
    status.as_str()
}
