use ledgeria_accounting_domain::AccountingDate;
use serde::{Deserialize, Serialize};

use crate::BankingError;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BankAccountType {
    Checking,
    Savings,
    CreditCard,
    Cash,
    Other,
}
impl BankAccountType {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Checking => "checking",
            Self::Savings => "savings",
            Self::CreditCard => "credit_card",
            Self::Cash => "cash",
            Self::Other => "other",
        }
    }
    pub fn is_liability(self) -> bool {
        matches!(self, Self::CreditCard)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BankDirection {
    Inflow,
    Outflow,
}
impl BankDirection {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Inflow => "inflow",
            Self::Outflow => "outflow",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BankTransactionSource {
    Import,
    Manual,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ReconciliationStatus {
    Draft,
    Completed,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BankAccount {
    pub id: String,
    pub organization_id: String,
    pub name: String,
    pub institution_name: Option<String>,
    pub account_type: BankAccountType,
    pub currency_code: String,
    pub ledger_account_id: String,
    pub opening_balance_minor: i64,
    pub opening_balance_date: AccountingDate,
    pub masked_identifier: Option<String>,
    pub is_active: bool,
}
impl BankAccount {
    pub fn validate(&self) -> Result<(), BankingError> {
        if self.name.trim().is_empty() {
            return Err(BankingError::EmptyAccountName);
        }
        if self.currency_code.len() != 3
            || !self.currency_code.bytes().all(|b| b.is_ascii_uppercase())
        {
            return Err(BankingError::InvalidCurrency);
        }
        Ok(())
    }
    pub fn expected_ledger_effect(
        &self,
        direction: BankDirection,
        amount_minor: i64,
    ) -> (i64, i64) {
        if self.account_type.is_liability() {
            match direction {
                BankDirection::Outflow => (0, amount_minor),
                BankDirection::Inflow => (amount_minor, 0),
            }
        } else {
            match direction {
                BankDirection::Inflow => (amount_minor, 0),
                BankDirection::Outflow => (0, amount_minor),
            }
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BankTransaction {
    pub id: String,
    pub organization_id: String,
    pub bank_account_id: String,
    pub date: AccountingDate,
    pub description: String,
    pub direction: BankDirection,
    pub amount_minor: i64,
    pub balance_minor: Option<i64>,
    pub reference: Option<String>,
    pub source_kind: BankTransactionSource,
    pub import_batch_id: Option<String>,
    pub fingerprint: Option<String>,
    pub is_matched: bool,
    pub journal_entry_line_id: Option<String>,
    pub is_reconciled: bool,
}
impl BankTransaction {
    pub fn validate(&self) -> Result<(), BankingError> {
        if self.amount_minor <= 0 {
            return Err(BankingError::NonPositiveAmount);
        }
        if self.description.trim().is_empty() {
            return Err(BankingError::EmptyDescription);
        }
        Ok(())
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MatchCandidate {
    pub journal_entry_line_id: String,
    pub journal_entry_id: String,
    pub entry_number: i64,
    pub date: AccountingDate,
    pub entry_description: String,
    pub line_description: Option<String>,
    pub amount_minor: i64,
    pub day_distance: i64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Reconciliation {
    pub id: String,
    pub organization_id: String,
    pub bank_account_id: String,
    pub starts_on: AccountingDate,
    pub ends_on: AccountingDate,
    pub statement_ending_balance_minor: i64,
    pub ledger_ending_balance_minor: i64,
    pub difference_minor: i64,
    pub status: ReconciliationStatus,
    pub matched_transaction_count: i64,
    pub unmatched_transaction_count: i64,
    pub notes: Option<String>,
}
impl Reconciliation {
    pub fn validate_range(&self) -> Result<(), BankingError> {
        if self.ends_on < self.starts_on {
            Err(BankingError::InvalidReconciliationRange)
        } else {
            Ok(())
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BankAccountSummary {
    pub account: BankAccount,
    pub statement_balance_minor: i64,
    pub ledger_balance_minor: i64,
    pub reconciled_balance_minor: i64,
    pub unmatched_count: i64,
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn asset_and_credit_card_direction_map_to_opposite_ledger_sides() {
        let mut a = BankAccount {
            id: "a".into(),
            organization_id: "o".into(),
            name: "Banco".into(),
            institution_name: None,
            account_type: BankAccountType::Checking,
            currency_code: "USD".into(),
            ledger_account_id: "gl".into(),
            opening_balance_minor: 0,
            opening_balance_date: AccountingDate::parse("2026-01-01").unwrap(),
            masked_identifier: None,
            is_active: true,
        };
        assert_eq!(
            a.expected_ledger_effect(BankDirection::Inflow, 100),
            (100, 0)
        );
        assert_eq!(
            a.expected_ledger_effect(BankDirection::Outflow, 100),
            (0, 100)
        );
        a.account_type = BankAccountType::CreditCard;
        assert_eq!(
            a.expected_ledger_effect(BankDirection::Outflow, 100),
            (0, 100)
        );
        assert_eq!(
            a.expected_ledger_effect(BankDirection::Inflow, 100),
            (100, 0)
        );
    }
}
