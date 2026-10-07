use serde::{Deserialize, Serialize};

use crate::AccountingError;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AccountType {
    Asset,
    Liability,
    Equity,
    Income,
    Cost,
    Expense,
}

impl AccountType {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Asset => "asset",
            Self::Liability => "liability",
            Self::Equity => "equity",
            Self::Income => "income",
            Self::Cost => "cost",
            Self::Expense => "expense",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum NormalBalance {
    Debit,
    Credit,
}

impl NormalBalance {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Debit => "debit",
            Self::Credit => "credit",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Account {
    pub id: String,
    pub organization_id: String,
    pub code: String,
    pub name: String,
    pub parent_account_id: Option<String>,
    pub account_type: AccountType,
    pub normal_balance: NormalBalance,
    pub is_postable: bool,
    pub is_active: bool,
}

impl Account {
    pub fn validate(&self) -> Result<(), AccountingError> {
        if self.id.trim().is_empty() {
            return Err(AccountingError::EmptyIdentifier("account.id"));
        }
        if self.organization_id.trim().is_empty() {
            return Err(AccountingError::EmptyIdentifier("account.organization_id"));
        }
        if self.code.trim().is_empty() || self.code.len() > 32 {
            return Err(AccountingError::InvalidAccountCode);
        }
        if self.name.trim().is_empty() {
            return Err(AccountingError::EmptyAccountName);
        }
        Ok(())
    }
}
