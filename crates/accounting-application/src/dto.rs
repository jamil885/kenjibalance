use ledgeria_accounting_domain::{
    AccountType, EntryKind, JournalEntryLine, NormalBalance, PeriodStatus,
};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone)]
pub struct ChartAccountTemplate {
    pub code: &'static str,
    pub name: &'static str,
    pub parent_code: Option<&'static str>,
    pub account_type: AccountType,
    pub normal_balance: NormalBalance,
    pub is_postable: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CreateAccountCommand {
    pub organization_id: String,
    pub code: String,
    pub name: String,
    pub parent_account_id: Option<String>,
    pub account_type: AccountType,
    pub normal_balance: NormalBalance,
    pub is_postable: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct UpdateAccountCommand {
    pub organization_id: String,
    pub account_id: String,
    pub code: String,
    pub name: String,
    pub parent_account_id: Option<String>,
    pub account_type: AccountType,
    pub normal_balance: NormalBalance,
    pub is_postable: bool,
    pub is_active: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CreatePeriodCommand {
    pub organization_id: String,
    pub name: String,
    pub starts_on: String,
    pub ends_on: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ChangePeriodStatusCommand {
    pub organization_id: String,
    pub period_id: String,
    pub status: PeriodStatus,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct DraftLineInput {
    pub account_id: String,
    pub description: Option<String>,
    pub debit_minor: i64,
    pub credit_minor: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CreateJournalEntryCommand {
    pub organization_id: String,
    pub date: String,
    pub description: String,
    pub kind: EntryKind,
    pub created_by: String,
    pub lines: Vec<DraftLineInput>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReverseJournalEntryCommand {
    pub organization_id: String,
    pub entry_id: String,
    pub date: String,
    pub description: String,
    pub created_by: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReportRange {
    pub organization_id: String,
    pub from_date: String,
    pub to_date: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct LedgerQuery {
    pub organization_id: String,
    pub account_id: String,
    pub from_date: String,
    pub to_date: String,
}

pub(crate) fn build_line(id: String, currency: &str, input: DraftLineInput) -> JournalEntryLine {
    JournalEntryLine {
        id,
        account_id: input.account_id,
        description: input.description,
        debit_minor: input.debit_minor,
        credit_minor: input.credit_minor,
        currency_code: currency.to_owned(),
    }
}
