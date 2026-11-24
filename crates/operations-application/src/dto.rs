use ledgeria_operations_domain::{
    EquityMovementType, LiabilityType, OperationKind, PayableSourceKind,
};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct PartyCommand {
    pub organization_id: String,
    pub name: String,
    pub tax_id: Option<String>,
    pub email: Option<String>,
    pub phone: Option<String>,
    pub notes: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RecordOperationCommand {
    pub organization_id: String,
    pub kind: OperationKind,
    pub date: String,
    pub counterparty_name: Option<String>,
    pub concept: String,
    pub amount_minor: i64,
    pub tax_minor: i64,
    pub primary_account_id: String,
    pub settlement_account_id: String,
    pub tax_account_id: Option<String>,
    pub document_reference: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RegisterAssetCommand {
    pub organization_id: String,
    pub acquisition_date: String,
    pub description: String,
    pub cost_minor: i64,
    pub residual_value_minor: i64,
    pub useful_life_months: i64,
    pub asset_account_id: String,
    pub accumulated_depreciation_account_id: String,
    pub settlement_account_id: String,
    pub document_reference: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RecordDepreciationCommand {
    pub organization_id: String,
    pub asset_id: String,
    pub date: String,
    pub depreciation_expense_account_id: String,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RegisterLiabilityCommand {
    pub organization_id: String,
    pub liability_type: LiabilityType,
    pub date: String,
    pub lender: Option<String>,
    pub description: String,
    pub principal_minor: i64,
    pub liability_account_id: String,
    pub settlement_account_id: String,
    pub document_reference: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RecordEquityMovementCommand {
    pub organization_id: String,
    pub movement_type: EquityMovementType,
    pub date: String,
    pub description: String,
    pub amount_minor: i64,
    pub equity_account_id: String,
    pub counterpart_account_id: String,
    pub document_reference: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CreateReceivableCommand {
    pub organization_id: String,
    pub customer_id: String,
    pub document_reference: Option<String>,
    pub issue_date: String,
    pub due_date: String,
    pub concept: String,
    pub amount_minor: i64,
    pub tax_minor: i64,
    pub receivable_account_id: String,
    pub income_account_id: String,
    pub tax_liability_account_id: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RecordReceivablePaymentCommand {
    pub organization_id: String,
    pub receivable_id: String,
    pub payment_date: String,
    pub amount_minor: i64,
    pub settlement_account_id: String,
    pub reference: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CreatePayableCommand {
    pub organization_id: String,
    pub supplier_id: String,
    pub document_reference: Option<String>,
    pub issue_date: String,
    pub due_date: String,
    pub concept: String,
    pub source_kind: PayableSourceKind,
    pub amount_minor: i64,
    pub tax_minor: i64,
    pub payable_account_id: String,
    pub source_account_id: String,
    pub tax_asset_account_id: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct RecordPayablePaymentCommand {
    pub organization_id: String,
    pub payable_id: String,
    pub payment_date: String,
    pub amount_minor: i64,
    pub settlement_account_id: String,
    pub reference: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReceivableDraft {
    pub id: String,
    pub organization_id: String,
    pub customer_id: String,
    pub document_reference: Option<String>,
    pub issue_date: String,
    pub due_date: String,
    pub concept: String,
    pub amount_minor: i64,
    pub tax_minor: i64,
    pub receivable_account_id: String,
    pub income_account_id: String,
    pub tax_liability_account_id: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct PayableDraft {
    pub id: String,
    pub organization_id: String,
    pub supplier_id: String,
    pub document_reference: Option<String>,
    pub issue_date: String,
    pub due_date: String,
    pub concept: String,
    pub source_kind: PayableSourceKind,
    pub amount_minor: i64,
    pub tax_minor: i64,
    pub payable_account_id: String,
    pub source_account_id: String,
    pub tax_asset_account_id: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}
