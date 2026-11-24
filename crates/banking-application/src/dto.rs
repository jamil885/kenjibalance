use ledgeria_banking_domain::{BankAccountType, BankDirection};
use ledgeria_importing_domain::{BankColumnMapping, ImportFormat, NormalizedBankRow};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CreateBankAccountCommand {
    pub organization_id: String,
    pub name: String,
    pub institution_name: Option<String>,
    pub account_type: BankAccountType,
    pub currency_code: String,
    pub ledger_account_id: String,
    pub opening_balance_minor: i64,
    pub opening_balance_date: String,
    pub masked_identifier: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CreateManualBankTransactionCommand {
    pub organization_id: String,
    pub bank_account_id: String,
    pub date: String,
    pub description: String,
    pub direction: BankDirection,
    pub amount_minor: i64,
    pub balance_minor: Option<i64>,
    pub reference: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct StageBankImportCommand {
    pub organization_id: String,
    pub bank_account_id: String,
    pub file_name: String,
    pub source_file_hash: String,
    pub format: ImportFormat,
    pub sheet_name: Option<String>,
    pub mapping: BankColumnMapping,
    pub rows: Vec<NormalizedBankRow>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ConfirmBankImportCommand {
    pub organization_id: String,
    pub batch_id: String,
    pub selected_row_ids: Vec<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BankImportRowPreview {
    pub id: String,
    pub source_row_number: i64,
    pub transaction_date: Option<String>,
    pub description: Option<String>,
    pub direction: Option<BankDirection>,
    pub amount_minor: Option<i64>,
    pub balance_minor: Option<i64>,
    pub reference: Option<String>,
    pub validation_status: String,
    pub validation_message: Option<String>,
    pub duplicate_of_transaction_id: Option<String>,
    pub selected: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BankImportPreview {
    pub batch_id: String,
    pub file_name: String,
    pub status: String,
    pub total_rows: i64,
    pub valid_rows: i64,
    pub duplicate_rows: i64,
    pub invalid_rows: i64,
    pub rows: Vec<BankImportRowPreview>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MatchBankTransactionCommand {
    pub organization_id: String,
    pub bank_transaction_id: String,
    pub journal_entry_line_id: String,
    pub matched_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct StartReconciliationCommand {
    pub organization_id: String,
    pub bank_account_id: String,
    pub starts_on: String,
    pub ends_on: String,
    pub statement_ending_balance_minor: i64,
    pub notes: Option<String>,
    pub created_by: String,
}
