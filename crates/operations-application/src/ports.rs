use ledgeria_accounting_domain::{Account, AccountingPeriod, JournalEntry};
use ledgeria_operations_domain::{
    AssetDepreciationRecord, AssetRecord, EquityMovementRecord, LiabilityRecord, OpenItemRecord,
    OperationRecord, Party,
};
use thiserror::Error;

use crate::{PartyCommand, PayableDraft, ReceivableDraft};

#[derive(Debug, Error)]
#[error("{message}")]
pub struct OperationsRepositoryError {
    pub message: String,
}
impl OperationsRepositoryError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }
}

pub trait OperationsRepository {
    fn new_id(&self, prefix: &str) -> Result<String, OperationsRepositoryError>;
    fn organization_base_currency(
        &self,
        organization_id: &str,
    ) -> Result<String, OperationsRepositoryError>;
    fn find_period_for_date(
        &self,
        organization_id: &str,
        date: &str,
    ) -> Result<AccountingPeriod, OperationsRepositoryError>;
    fn load_accounts(
        &self,
        organization_id: &str,
        account_ids: &[String],
    ) -> Result<Vec<Account>, OperationsRepositoryError>;

    fn create_customer(&self, command: PartyCommand) -> Result<Party, OperationsRepositoryError>;
    fn list_customers(
        &self,
        organization_id: &str,
    ) -> Result<Vec<Party>, OperationsRepositoryError>;
    fn create_supplier(&self, command: PartyCommand) -> Result<Party, OperationsRepositoryError>;
    fn list_suppliers(
        &self,
        organization_id: &str,
    ) -> Result<Vec<Party>, OperationsRepositoryError>;

    fn commit_operation(
        &self,
        operation: &OperationRecord,
        entry: &JournalEntry,
    ) -> Result<OperationRecord, OperationsRepositoryError>;
    fn list_operations(
        &self,
        organization_id: &str,
    ) -> Result<Vec<OperationRecord>, OperationsRepositoryError>;

    fn commit_asset(
        &self,
        asset: &AssetRecord,
        entry: &JournalEntry,
    ) -> Result<AssetRecord, OperationsRepositoryError>;
    fn load_asset(
        &self,
        organization_id: &str,
        asset_id: &str,
    ) -> Result<AssetRecord, OperationsRepositoryError>;
    fn list_assets(
        &self,
        organization_id: &str,
    ) -> Result<Vec<AssetRecord>, OperationsRepositoryError>;
    fn asset_depreciation_totals(
        &self,
        organization_id: &str,
        asset_id: &str,
    ) -> Result<(i64, i64), OperationsRepositoryError>;
    fn commit_asset_depreciation(
        &self,
        depreciation: &AssetDepreciationRecord,
        entry: &JournalEntry,
    ) -> Result<AssetDepreciationRecord, OperationsRepositoryError>;

    fn commit_liability(
        &self,
        liability: &LiabilityRecord,
        entry: &JournalEntry,
    ) -> Result<LiabilityRecord, OperationsRepositoryError>;
    fn list_liabilities(
        &self,
        organization_id: &str,
    ) -> Result<Vec<LiabilityRecord>, OperationsRepositoryError>;
    fn commit_equity_movement(
        &self,
        movement: &EquityMovementRecord,
        entry: &JournalEntry,
    ) -> Result<EquityMovementRecord, OperationsRepositoryError>;
    fn list_equity_movements(
        &self,
        organization_id: &str,
    ) -> Result<Vec<EquityMovementRecord>, OperationsRepositoryError>;

    fn commit_receivable(
        &self,
        draft: &ReceivableDraft,
        entry: &JournalEntry,
    ) -> Result<OpenItemRecord, OperationsRepositoryError>;
    fn list_receivables(
        &self,
        organization_id: &str,
    ) -> Result<Vec<OpenItemRecord>, OperationsRepositoryError>;
    fn load_receivable(
        &self,
        organization_id: &str,
        receivable_id: &str,
    ) -> Result<OpenItemRecord, OperationsRepositoryError>;
    fn receivable_account_id(
        &self,
        organization_id: &str,
        receivable_id: &str,
    ) -> Result<String, OperationsRepositoryError>;
    #[allow(clippy::too_many_arguments)]
    fn commit_receivable_payment(
        &self,
        payment_id: &str,
        receivable: &OpenItemRecord,
        payment_date: &str,
        amount_minor: i64,
        settlement_account_id: &str,
        reference: Option<&str>,
        notes: Option<&str>,
        created_by: &str,
        entry: &JournalEntry,
    ) -> Result<OpenItemRecord, OperationsRepositoryError>;

    fn commit_payable(
        &self,
        draft: &PayableDraft,
        entry: &JournalEntry,
    ) -> Result<OpenItemRecord, OperationsRepositoryError>;
    fn list_payables(
        &self,
        organization_id: &str,
    ) -> Result<Vec<OpenItemRecord>, OperationsRepositoryError>;
    fn load_payable(
        &self,
        organization_id: &str,
        payable_id: &str,
    ) -> Result<OpenItemRecord, OperationsRepositoryError>;
    fn payable_account_id(
        &self,
        organization_id: &str,
        payable_id: &str,
    ) -> Result<String, OperationsRepositoryError>;
    #[allow(clippy::too_many_arguments)]
    fn commit_payable_payment(
        &self,
        payment_id: &str,
        payable: &OpenItemRecord,
        payment_date: &str,
        amount_minor: i64,
        settlement_account_id: &str,
        reference: Option<&str>,
        notes: Option<&str>,
        created_by: &str,
        entry: &JournalEntry,
    ) -> Result<OpenItemRecord, OperationsRepositoryError>;
}
