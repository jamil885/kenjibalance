use ledgeria_accounting_domain::{AccountType, AccountingDate};
use ledgeria_banking_domain::{
    BankAccount, BankAccountSummary, BankTransaction, BankingError, MatchCandidate, Reconciliation,
};
use ledgeria_importing_domain::ImportRowStatus;
use thiserror::Error;

use crate::{
    BankImportPreview, BankingRepository, BankingRepositoryError, ConfirmBankImportCommand,
    CreateBankAccountCommand, CreateManualBankTransactionCommand, MatchBankTransactionCommand,
    StageBankImportCommand, StartReconciliationCommand,
};

#[derive(Debug, Error)]
pub enum BankingApplicationError {
    #[error(transparent)]
    Domain(#[from] BankingError),
    #[error(transparent)]
    Repository(#[from] BankingRepositoryError),
    #[error("fecha inválida: {0}")]
    InvalidDate(String),
}

pub struct BankingService<R: BankingRepository> {
    repository: R,
}
impl<R: BankingRepository> BankingService<R> {
    pub fn new(repository: R) -> Self {
        Self { repository }
    }
    pub fn create_bank_account(
        &self,
        command: CreateBankAccountCommand,
    ) -> Result<BankAccount, BankingApplicationError> {
        let date = AccountingDate::parse(command.opening_balance_date.clone()).map_err(|_| {
            BankingApplicationError::InvalidDate(command.opening_balance_date.clone())
        })?;
        let probe = BankAccount {
            id: "probe".into(),
            organization_id: command.organization_id.clone(),
            name: command.name.clone(),
            institution_name: command.institution_name.clone(),
            account_type: command.account_type,
            currency_code: command.currency_code.clone(),
            ledger_account_id: command.ledger_account_id.clone(),
            opening_balance_minor: command.opening_balance_minor,
            opening_balance_date: date,
            masked_identifier: command.masked_identifier.clone(),
            is_active: true,
        };
        probe.validate()?;
        let account_type = self
            .repository
            .ledger_account_type(&command.organization_id, &command.ledger_account_id)?;
        let ok = match command.account_type {
            ledgeria_banking_domain::BankAccountType::CreditCard => {
                account_type == AccountType::Liability
            }
            ledgeria_banking_domain::BankAccountType::Other => {
                matches!(account_type, AccountType::Asset | AccountType::Liability)
            }
            _ => account_type == AccountType::Asset,
        };
        if !ok {
            return Err(
                BankingError::LedgerAccountTypeMismatch(command.ledger_account_id.clone()).into(),
            );
        }
        Ok(self.repository.create_bank_account(&command)?)
    }
    pub fn list_bank_accounts(
        &self,
        organization_id: &str,
    ) -> Result<Vec<BankAccount>, BankingApplicationError> {
        Ok(self.repository.list_bank_accounts(organization_id)?)
    }
    pub fn account_summary(
        &self,
        organization_id: &str,
        bank_account_id: &str,
    ) -> Result<BankAccountSummary, BankingApplicationError> {
        Ok(self
            .repository
            .account_summary(organization_id, bank_account_id)?)
    }
    pub fn create_manual_transaction(
        &self,
        command: CreateManualBankTransactionCommand,
    ) -> Result<BankTransaction, BankingApplicationError> {
        AccountingDate::parse(command.date.clone())
            .map_err(|_| BankingApplicationError::InvalidDate(command.date.clone()))?;
        if command.amount_minor <= 0 {
            return Err(BankingError::NonPositiveAmount.into());
        }
        if command.description.trim().is_empty() {
            return Err(BankingError::EmptyDescription.into());
        }
        Ok(self.repository.create_manual_transaction(&command)?)
    }
    pub fn list_transactions(
        &self,
        organization_id: &str,
        bank_account_id: &str,
    ) -> Result<Vec<BankTransaction>, BankingApplicationError> {
        Ok(self
            .repository
            .list_transactions(organization_id, bank_account_id)?)
    }
    pub fn stage_import(
        &self,
        command: StageBankImportCommand,
    ) -> Result<BankImportPreview, BankingApplicationError> {
        let mut checked = Vec::with_capacity(command.rows.len());
        for mut row in command.rows.clone() {
            let duplicate = if row.validation_status == ImportRowStatus::Valid {
                if let Some(fp) = row.fingerprint.as_deref() {
                    self.repository.find_duplicate(
                        &command.organization_id,
                        &command.bank_account_id,
                        fp,
                    )?
                } else {
                    None
                }
            } else {
                None
            };
            let selected = duplicate.is_none() && row.validation_status == ImportRowStatus::Valid;
            if duplicate.is_some() {
                row.validation_status = ImportRowStatus::PossibleDuplicate;
                row.validation_message =
                    Some("posible duplicado de un movimiento ya importado".into())
            }
            checked.push((row, duplicate, selected));
        }
        Ok(self.repository.stage_import(&command, &checked)?)
    }
    pub fn confirm_import(
        &self,
        command: ConfirmBankImportCommand,
    ) -> Result<Vec<BankTransaction>, BankingApplicationError> {
        if command.selected_row_ids.is_empty() {
            return Err(BankingError::NoRowsSelected.into());
        }
        Ok(self.repository.confirm_import(
            &command.organization_id,
            &command.batch_id,
            &command.selected_row_ids,
            &command.created_by,
        )?)
    }
    pub fn match_candidates(
        &self,
        organization_id: &str,
        bank_transaction_id: &str,
    ) -> Result<Vec<MatchCandidate>, BankingApplicationError> {
        Ok(self
            .repository
            .match_candidates(organization_id, bank_transaction_id)?)
    }
    pub fn match_transaction(
        &self,
        command: MatchBankTransactionCommand,
    ) -> Result<BankTransaction, BankingApplicationError> {
        Ok(self.repository.match_transaction(
            &command.organization_id,
            &command.bank_transaction_id,
            &command.journal_entry_line_id,
            &command.matched_by,
        )?)
    }
    pub fn unmatch_transaction(
        &self,
        organization_id: &str,
        bank_transaction_id: &str,
    ) -> Result<BankTransaction, BankingApplicationError> {
        Ok(self
            .repository
            .unmatch_transaction(organization_id, bank_transaction_id)?)
    }
    pub fn start_reconciliation(
        &self,
        command: StartReconciliationCommand,
    ) -> Result<Reconciliation, BankingApplicationError> {
        let start = AccountingDate::parse(command.starts_on.clone())
            .map_err(|_| BankingApplicationError::InvalidDate(command.starts_on.clone()))?;
        let end = AccountingDate::parse(command.ends_on.clone())
            .map_err(|_| BankingApplicationError::InvalidDate(command.ends_on.clone()))?;
        if end < start {
            return Err(BankingError::InvalidReconciliationRange.into());
        }
        Ok(self.repository.start_reconciliation(
            &command.organization_id,
            &command.bank_account_id,
            &command.starts_on,
            &command.ends_on,
            command.statement_ending_balance_minor,
            command.notes.as_deref(),
            &command.created_by,
        )?)
    }
    pub fn complete_reconciliation(
        &self,
        organization_id: &str,
        reconciliation_id: &str,
    ) -> Result<Reconciliation, BankingApplicationError> {
        Ok(self
            .repository
            .complete_reconciliation(organization_id, reconciliation_id)?)
    }
    pub fn list_reconciliations(
        &self,
        organization_id: &str,
        bank_account_id: &str,
    ) -> Result<Vec<Reconciliation>, BankingApplicationError> {
        Ok(self
            .repository
            .list_reconciliations(organization_id, bank_account_id)?)
    }
}
