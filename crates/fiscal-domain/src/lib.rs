use serde::{Deserialize, Serialize};
use thiserror::Error;
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TaxpayerType {
    NaturalPerson,
    LegalEntity,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ItbmsFrequency {
    None,
    Monthly,
    Quarterly,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct FiscalProfile {
    pub id: String,
    pub organization_id: String,
    pub taxpayer_type: TaxpayerType,
    pub ruc: Option<String>,
    pub itbms_applicable: bool,
    pub itbms_frequency: ItbmsFrequency,
    pub fiscal_year_end: String,
    pub rule_set_version: String,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TaxLine {
    pub label: String,
    pub amount_minor: i64,
    pub rule_key: Option<String>,
    pub source_account_ids: Vec<String>,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TaxPreparation {
    pub tax_type: String,
    pub tax_year: i32,
    pub form_code: String,
    pub rule_set_version: String,
    pub gross_income_minor: i64,
    pub deductible_costs_minor: i64,
    pub deductible_expenses_minor: i64,
    pub deductions_minor: i64,
    pub taxable_base_minor: i64,
    pub calculated_tax_minor: i64,
    pub lines: Vec<TaxLine>,
    pub warnings: Vec<String>,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ItbmsPreparation {
    pub tax_year: i32,
    pub form_code: String,
    pub generated_minor: i64,
    pub creditable_minor: i64,
    pub withheld_minor: i64,
    pub net_payable_minor: i64,
    pub lines: Vec<TaxLine>,
    pub warnings: Vec<String>,
}
#[derive(Debug, Error)]
pub enum FiscalError {
    #[error("base fiscal negativa no válida para este cálculo")]
    NegativeBase,
    #[error("perfil fiscal incompatible con la regla solicitada")]
    ProfileMismatch,
    #[error("paquete de reglas fiscal inválido: {0}")]
    InvalidRulePack(String),
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TaxAccountMapping {
    pub id: String,
    pub organization_id: String,
    pub account_id: String,
    pub tax_year: i32,
    pub category: String,
    pub notes: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct FiscalObligation {
    pub tax_type: String,
    pub label: String,
    pub form_code: String,
    pub period_label: String,
    pub due_rule: String,
    pub status: String,
    pub requires_calendar_verification: bool,
}
