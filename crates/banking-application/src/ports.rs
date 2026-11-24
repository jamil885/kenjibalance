use ledgeria_accounting_domain::AccountType;
use ledgeria_banking_domain::{
    BankAccount, BankAccountSummary, BankTransaction, MatchCandidate, Reconciliation,
};
use ledgeria_importing_domain::NormalizedBankRow;
use thiserror::Error;

use crate::{
    BankImportPreview, CreateBankAccountCommand, CreateManualBankTransactionCommand,
    StageBankImportCommand,
};

#[derive(Debug, Error)]
#[error("{message}")]
pub struct BankingRepositoryError {
    pub message: String,
}
impl BankingRepositoryError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }
}

pub trait BankingRepository {
    fn new_id(&self, prefix: &str) -> Result<String, BankingRepositoryError>;
    fn ledger_account_type(
        &self,
        organization_id: &str,
        account_id: &str,
    ) -> Result<AccountType, BankingRepositoryError>;
    fn create_bank_account(
        &self,
        command: &CreateBankAccountCommand,
    ) -> Result<BankAccount, BankingRepositoryError>;
    fn list_bank_accounts(
        &self,
        organization_id: &str,
    ) -> Result<Vec<BankAccount>, BankingRepositoryError>;
    fn account_summary(
        &self,
        organization_id: &str,
        bank_account_id: &str,
    ) -> Result<BankAccountSummary, BankingRepositoryError>;
    fn create_manual_transaction(
        &self,
        command: &CreateManualBankTransactionCommand,
    ) -> Result<BankTransaction, BankingRepositoryError>;
    fn list_transactions(
        &self,
        organization_id: &str,
        bank_account_id: &str,
    ) -> Result<Vec<BankTransaction>, BankingRepositoryError>;
    fn find_duplicate(
        &self,
        organization_id: &str,
        bank_account_id: &str,
        fingerprint: &str,
    ) -> Result<Option<String>, BankingRepositoryError>;
    fn stage_import(
        &self,
        command: &StageBankImportCommand,
        rows: &[(NormalizedBankRow, Option<String>, bool)],
    ) -> Result<BankImportPreview, BankingRepositoryError>;
    fn confirm_import(
        &self,
        organization_id: &str,
        batch_id: &str,
        selected_row_ids: &[String],
        created_by: &str,
    ) -> Result<Vec<BankTransaction>, BankingRepositoryError>;
    fn match_candidates(
        &self,
        organization_id: &str,
        bank_transaction_id: &str,
    ) -> Result<Vec<MatchCandidate>, BankingRepositoryError>;
    fn match_transaction(
        &self,
        organization_id: &str,
        bank_transaction_id: &str,
        journal_entry_line_id: &str,
        matched_by: &str,
    ) -> Result<BankTransaction, BankingRepositoryError>;
    fn unmatch_transaction(
        &self,
        organization_id: &str,
        bank_transaction_id: &str,
    ) -> Result<BankTransaction, BankingRepositoryError>;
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
    ) -> Result<Reconciliation, BankingRepositoryError>;
    fn complete_reconciliation(
        &self,
        organization_id: &str,
        reconciliation_id: &str,
    ) -> Result<Reconciliation, BankingRepositoryError>;
    fn list_reconciliations(
        &self,
        organization_id: &str,
        bank_account_id: &str,
    ) -> Result<Vec<Reconciliation>, BankingRepositoryError>;
}
