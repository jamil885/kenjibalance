use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CashFlowRole {
    Operating,
    Investing,
    Financing,
    Unclassified,
}
impl CashFlowRole {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Operating => "operating",
            Self::Investing => "investing",
            Self::Financing => "financing",
            Self::Unclassified => "unclassified",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct StatementRow {
    pub account_id: String,
    pub account_code: String,
    pub account_name: String,
    pub amount_minor: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct StatementOfFinancialPosition {
    pub organization_id: String,
    pub from_date: String,
    pub to_date: String,
    pub assets: Vec<StatementRow>,
    pub liabilities: Vec<StatementRow>,
    pub equity: Vec<StatementRow>,
    pub current_result_minor: i64,
    pub total_assets_minor: i64,
    pub total_liabilities_minor: i64,
    pub total_equity_minor: i64,
    pub equation_difference_minor: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct IncomeStatement {
    pub organization_id: String,
    pub from_date: String,
    pub to_date: String,
    pub income: Vec<StatementRow>,
    pub costs: Vec<StatementRow>,
    pub expenses: Vec<StatementRow>,
    pub total_income_minor: i64,
    pub total_costs_minor: i64,
    pub gross_profit_minor: i64,
    pub total_expenses_minor: i64,
    pub result_minor: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CashFlowStatement {
    pub organization_id: String,
    pub from_date: String,
    pub to_date: String,
    pub operating_minor: i64,
    pub investing_minor: i64,
    pub financing_minor: i64,
    pub unclassified_minor: i64,
    pub net_change_minor: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct EquityStatement {
    pub organization_id: String,
    pub from_date: String,
    pub to_date: String,
    pub accounts: Vec<StatementRow>,
    pub opening_equity_minor: i64,
    pub contributions_minor: i64,
    pub withdrawals_minor: i64,
    pub result_minor: i64,
    pub closing_equity_minor: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct FinancialReportBundle {
    pub financial_position: StatementOfFinancialPosition,
    pub income_statement: IncomeStatement,
    pub cash_flow: CashFlowStatement,
    pub equity_statement: EquityStatement,
}
