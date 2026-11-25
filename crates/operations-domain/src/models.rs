use ledgeria_accounting_domain::AccountingDate;
use serde::{Deserialize, Serialize};

use crate::OperationsError;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OperationKind {
    Income,
    Cost,
    Expense,
}
impl OperationKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Income => "income",
            Self::Cost => "cost",
            Self::Expense => "expense",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LiabilityType {
    Loan,
    CreditCard,
    Other,
}
impl LiabilityType {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Loan => "loan",
            Self::CreditCard => "credit_card",
            Self::Other => "other",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum EquityMovementType {
    Contribution,
    Withdrawal,
    Capital,
    ProfitAllocation,
}
impl EquityMovementType {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Contribution => "contribution",
            Self::Withdrawal => "withdrawal",
            Self::Capital => "capital",
            Self::ProfitAllocation => "profit_allocation",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PayableSourceKind {
    Cost,
    Expense,
    Asset,
}
impl PayableSourceKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Cost => "cost",
            Self::Expense => "expense",
            Self::Asset => "asset",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OpenItemStatus {
    Pending,
    PartiallyPaid,
    Paid,
    Overdue,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DepreciationMethod {
    StraightLine,
}
impl DepreciationMethod {
    pub fn as_str(self) -> &'static str {
        "straight_line"
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Party {
    pub id: String,
    pub organization_id: String,
    pub name: String,
    pub tax_id: Option<String>,
    pub email: Option<String>,
    pub phone: Option<String>,
    pub notes: Option<String>,
    pub is_active: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct OperationRecord {
    pub id: String,
    pub organization_id: String,
    pub kind: OperationKind,
    pub date: AccountingDate,
    pub counterparty_name: Option<String>,
    pub concept: String,
    pub amount_minor: i64,
    pub tax_minor: i64,
    pub total_minor: i64,
    pub currency_code: String,
    pub primary_account_id: String,
    pub settlement_account_id: String,
    pub tax_account_id: Option<String>,
    pub journal_entry_id: String,
    pub document_reference: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

impl OperationRecord {
    pub fn validate(&self) -> Result<(), OperationsError> {
        validate_positive(self.amount_minor)?;
        validate_tax(self.tax_minor, self.tax_account_id.as_deref())?;
        validate_text(&self.concept, "concept")?;
        validate_currency(&self.currency_code)?;
        Ok(())
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AssetRecord {
    pub id: String,
    pub organization_id: String,
    pub acquisition_date: AccountingDate,
    pub description: String,
    pub cost_minor: i64,
    pub residual_value_minor: i64,
    pub useful_life_months: i64,
    pub depreciation_method: DepreciationMethod,
    pub asset_account_id: String,
    pub accumulated_depreciation_account_id: String,
    pub settlement_account_id: String,
    pub acquisition_journal_entry_id: String,
    pub document_reference: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

impl AssetRecord {
    pub fn validate(&self) -> Result<(), OperationsError> {
        validate_positive(self.cost_minor)?;
        validate_text(&self.description, "description")?;
        if self.residual_value_minor < 0 || self.residual_value_minor >= self.cost_minor {
            return Err(OperationsError::InvalidResidualValue);
        }
        if self.useful_life_months <= 0 {
            return Err(OperationsError::InvalidUsefulLife);
        }
        Ok(())
    }
    pub fn depreciable_base_minor(&self) -> i64 {
        self.cost_minor - self.residual_value_minor
    }
    pub fn next_straight_line_amount(
        &self,
        posted_count: i64,
        posted_minor: i64,
    ) -> Result<i64, OperationsError> {
        if posted_count >= self.useful_life_months {
            return Err(OperationsError::UsefulLifeExhausted);
        }
        let remaining = self.depreciable_base_minor() - posted_minor;
        if remaining <= 0 {
            return Err(OperationsError::FullyDepreciated);
        }
        if posted_count + 1 == self.useful_life_months {
            return Ok(remaining);
        }
        Ok((self.depreciable_base_minor() / self.useful_life_months)
            .max(1)
            .min(remaining))
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AssetDepreciationRecord {
    pub id: String,
    pub organization_id: String,
    pub asset_id: String,
    pub date: AccountingDate,
    pub amount_minor: i64,
    pub depreciation_expense_account_id: String,
    pub journal_entry_id: String,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct LiabilityRecord {
    pub id: String,
    pub organization_id: String,
    pub liability_type: LiabilityType,
    pub date: AccountingDate,
    pub lender: Option<String>,
    pub description: String,
    pub principal_minor: i64,
    pub liability_account_id: String,
    pub settlement_account_id: String,
    pub journal_entry_id: String,
    pub document_reference: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct EquityMovementRecord {
    pub id: String,
    pub organization_id: String,
    pub movement_type: EquityMovementType,
    pub date: AccountingDate,
    pub description: String,
    pub amount_minor: i64,
    pub equity_account_id: String,
    pub counterpart_account_id: String,
    pub journal_entry_id: String,
    pub document_reference: Option<String>,
    pub notes: Option<String>,
    pub created_by: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct OpenItemRecord {
    pub id: String,
    pub organization_id: String,
    pub party_id: String,
    pub party_name: String,
    pub document_reference: Option<String>,
    pub issue_date: AccountingDate,
    pub due_date: AccountingDate,
    pub concept: String,
    pub amount_minor: i64,
    pub tax_minor: i64,
    pub total_minor: i64,
    pub paid_minor: i64,
    pub pending_minor: i64,
    pub status: OpenItemStatus,
    pub journal_entry_id: String,
}

pub fn validate_positive(value: i64) -> Result<(), OperationsError> {
    if value > 0 {
        Ok(())
    } else {
        Err(OperationsError::NonPositiveAmount)
    }
}
pub fn validate_text(value: &str, field: &'static str) -> Result<(), OperationsError> {
    if value.trim().is_empty() {
        Err(OperationsError::EmptyText(field))
    } else {
        Ok(())
    }
}
pub fn validate_currency(value: &str) -> Result<(), OperationsError> {
    if value.len() == 3 && value.bytes().all(|b| b.is_ascii_uppercase()) {
        Ok(())
    } else {
        Err(OperationsError::InvalidCurrency)
    }
}
pub fn validate_tax(tax_minor: i64, tax_account_id: Option<&str>) -> Result<(), OperationsError> {
    if tax_minor < 0 {
        return Err(OperationsError::NegativeTax);
    }
    if tax_minor > 0 && tax_account_id.is_none() {
        return Err(OperationsError::MissingTaxAccount);
    }
    if tax_minor == 0 && tax_account_id.is_some() {
        return Err(OperationsError::UnexpectedTaxAccount);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn straight_line_absorbs_rounding_in_final_installment() {
        let asset = AssetRecord {
            id: "a".into(),
            organization_id: "o".into(),
            acquisition_date: AccountingDate::parse("2026-01-01").unwrap(),
            description: "Equipo".into(),
            cost_minor: 10_000,
            residual_value_minor: 0,
            useful_life_months: 3,
            depreciation_method: DepreciationMethod::StraightLine,
            asset_account_id: "fa".into(),
            accumulated_depreciation_account_id: "ad".into(),
            settlement_account_id: "cash".into(),
            acquisition_journal_entry_id: "je".into(),
            document_reference: None,
            notes: None,
            created_by: "u".into(),
        };
        assert_eq!(asset.next_straight_line_amount(0, 0).unwrap(), 3333);
        assert_eq!(asset.next_straight_line_amount(1, 3333).unwrap(), 3333);
        assert_eq!(asset.next_straight_line_amount(2, 6666).unwrap(), 3334);
    }
}
