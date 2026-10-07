use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TrialBalanceRow {
    pub account_id: String,
    pub account_code: String,
    pub account_name: String,
    pub debit_minor: i64,
    pub credit_minor: i64,
    pub balance_minor: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct GeneralLedgerRow {
    pub entry_id: String,
    pub entry_number: i64,
    pub date: String,
    pub description: String,
    pub line_description: Option<String>,
    pub debit_minor: i64,
    pub credit_minor: i64,
    pub running_balance_minor: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct GeneralLedgerReport {
    pub opening_balance_minor: i64,
    pub rows: Vec<GeneralLedgerRow>,
    pub closing_balance_minor: i64,
}
