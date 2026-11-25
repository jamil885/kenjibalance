use ledgeria_accounting_domain::{
    Account, AccountingPeriod, GeneralLedgerReport, JournalEntry, PeriodStatus, TrialBalanceRow,
};
use thiserror::Error;

use crate::{
    ChartAccountTemplate, CreateAccountCommand, CreatePeriodCommand, LedgerQuery, ReportRange,
    UpdateAccountCommand,
};

#[derive(Debug, Error)]
#[error("{message}")]
pub struct RepositoryError {
    pub message: String,
}

impl RepositoryError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }
}

pub trait AccountingRepository {
    fn new_id(&self, prefix: &str) -> Result<String, RepositoryError>;
    fn organization_base_currency(&self, organization_id: &str) -> Result<String, RepositoryError>;

    fn create_account(&self, command: CreateAccountCommand) -> Result<Account, RepositoryError>;
    fn list_accounts(&self, organization_id: &str) -> Result<Vec<Account>, RepositoryError>;
    fn update_account(&self, command: UpdateAccountCommand) -> Result<Account, RepositoryError>;
    fn account_has_history(
        &self,
        organization_id: &str,
        account_id: &str,
    ) -> Result<bool, RepositoryError>;
    fn seed_chart(
        &self,
        organization_id: &str,
        template: &[ChartAccountTemplate],
    ) -> Result<Vec<Account>, RepositoryError>;

    fn create_period(
        &self,
        command: CreatePeriodCommand,
    ) -> Result<AccountingPeriod, RepositoryError>;
    fn list_periods(&self, organization_id: &str)
    -> Result<Vec<AccountingPeriod>, RepositoryError>;
    fn set_period_status(
        &self,
        organization_id: &str,
        period_id: &str,
        status: PeriodStatus,
    ) -> Result<AccountingPeriod, RepositoryError>;
    fn find_period_for_date(
        &self,
        organization_id: &str,
        date: &str,
    ) -> Result<AccountingPeriod, RepositoryError>;

    fn save_draft(&self, entry: &JournalEntry) -> Result<JournalEntry, RepositoryError>;
    fn load_entry(
        &self,
        organization_id: &str,
        entry_id: &str,
    ) -> Result<JournalEntry, RepositoryError>;
    fn accounts_for_entry(&self, entry_id: &str) -> Result<Vec<Account>, RepositoryError>;
    fn list_drafts(&self, organization_id: &str) -> Result<Vec<JournalEntry>, RepositoryError>;
    fn post_draft(
        &self,
        organization_id: &str,
        entry_id: &str,
    ) -> Result<JournalEntry, RepositoryError>;
    fn delete_draft(&self, organization_id: &str, entry_id: &str) -> Result<(), RepositoryError>;
    fn commit_reversal(
        &self,
        original_entry_id: &str,
        reversal: &JournalEntry,
    ) -> Result<JournalEntry, RepositoryError>;
    fn list_journal(&self, range: &ReportRange) -> Result<Vec<JournalEntry>, RepositoryError>;
    fn trial_balance(&self, range: &ReportRange) -> Result<Vec<TrialBalanceRow>, RepositoryError>;
    fn general_ledger(&self, query: &LedgerQuery) -> Result<GeneralLedgerReport, RepositoryError>;
}
