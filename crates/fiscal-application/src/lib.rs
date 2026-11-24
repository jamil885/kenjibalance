use ledgeria_fiscal_domain::*;
use serde::Deserialize;
use thiserror::Error;
const PA_2026: &str = include_str!("../../../fiscal-rules/panama/2026/rules.json");
#[derive(Debug, Deserialize)]
struct Pack {
    metadata: Meta,
    income_tax: IncomeTax,
    itbms: ItbmsRules,
}
#[derive(Debug, Deserialize)]
struct Meta {
    version: String,
    tax_year: i32,
}
#[derive(Debug, Deserialize)]
struct IncomeTax {
    natural_person: Natural,
    legal_entity: Legal,
}
#[derive(Debug, Deserialize)]
struct Natural {
    form_code: String,
    brackets: Vec<Bracket>,
    annual_due_month_day: String,
}
#[derive(Debug, Deserialize)]
struct Legal {
    general_rate_basis_points: i64,
    form_code: String,
    annual_due_month_day: String,
}
#[derive(Debug, Deserialize)]
struct Bracket {
    up_to_minor: Option<i64>,
    from_exclusive_minor: Option<i64>,
    base_tax_minor: Option<i64>,
    rate_basis_points: i64,
}
#[derive(Debug, Deserialize)]
struct ItbmsRules {
    form_code: String,
    monthly_due_day: i32,
}
#[derive(Debug, Clone)]
pub struct MappingTotal {
    pub category: String,
    pub amount_minor: i64,
    pub account_ids: Vec<String>,
}
#[derive(Debug, Error)]
#[error("{message}")]
pub struct FiscalRepositoryError {
    pub message: String,
}
impl FiscalRepositoryError {
    pub fn new(v: impl Into<String>) -> Self {
        Self { message: v.into() }
    }
}
pub trait FiscalRepository {
    fn fiscal_profile(
        &self,
        organization_id: &str,
    ) -> Result<Option<FiscalProfile>, FiscalRepositoryError>;
    fn save_fiscal_profile(&self, profile: &FiscalProfile) -> Result<(), FiscalRepositoryError>;
    fn mapping_totals(
        &self,
        organization_id: &str,
        tax_year: i32,
        from: &str,
        to: &str,
    ) -> Result<Vec<MappingTotal>, FiscalRepositoryError>;
    fn save_account_mapping(
        &self,
        mapping: &TaxAccountMapping,
    ) -> Result<(), FiscalRepositoryError>;
    fn list_account_mappings(
        &self,
        organization_id: &str,
        tax_year: i32,
    ) -> Result<Vec<TaxAccountMapping>, FiscalRepositoryError>;
}
#[derive(Debug, Error)]
pub enum FiscalApplicationError {
    #[error(transparent)]
    Repository(#[from] FiscalRepositoryError),
    #[error(transparent)]
    Domain(#[from] FiscalError),
    #[error("perfil fiscal no configurado")]
    MissingProfile,
}
pub struct FiscalService<R> {
    repo: R,
    pack: Pack,
}
impl<R: FiscalRepository> FiscalService<R> {
    pub fn new(repo: R) -> Result<Self, FiscalApplicationError> {
        let pack: Pack = serde_json::from_str(PA_2026)
            .map_err(|e| FiscalError::InvalidRulePack(e.to_string()))?;
        Ok(Self { repo, pack })
    }
    pub fn rules_version(&self) -> &str {
        &self.pack.metadata.version
    }
    pub fn save_account_mapping(
        &self,
        mapping: &TaxAccountMapping,
    ) -> Result<(), FiscalApplicationError> {
        self.repo.save_account_mapping(mapping)?;
        Ok(())
    }
    pub fn list_account_mappings(
        &self,
        organization_id: &str,
        tax_year: i32,
    ) -> Result<Vec<TaxAccountMapping>, FiscalApplicationError> {
        Ok(self.repo.list_account_mappings(organization_id, tax_year)?)
    }

    pub fn obligations(
        &self,
        organization_id: &str,
    ) -> Result<Vec<FiscalObligation>, FiscalApplicationError> {
        let profile = self
            .repo
            .fiscal_profile(organization_id)?
            .ok_or(FiscalApplicationError::MissingProfile)?;
        let (form, due) = match profile.taxpayer_type {
            TaxpayerType::NaturalPerson => (
                self.pack.income_tax.natural_person.form_code.clone(),
                self.pack
                    .income_tax
                    .natural_person
                    .annual_due_month_day
                    .clone(),
            ),
            TaxpayerType::LegalEntity => (
                self.pack.income_tax.legal_entity.form_code.clone(),
                self.pack
                    .income_tax
                    .legal_entity
                    .annual_due_month_day
                    .clone(),
            ),
        };
        let mut obligations = vec![FiscalObligation {
            tax_type: "income_tax".into(),
            label: "Declaración jurada de renta".into(),
            form_code: form,
            period_label: format!("Año fiscal {}", self.pack.metadata.tax_year),
            due_rule: format!(
                "Vencimiento ordinario {} (mes-día); confirmar el calendario DGI del año de presentación.",
                due
            ),
            status: "por_preparar".into(),
            requires_calendar_verification: true,
        }];
        if profile.itbms_applicable {
            let (period,due_rule,verify)=match profile.itbms_frequency{
   ItbmsFrequency::Monthly=>("Mensual".to_owned(),format!("A más tardar el día {} de cada mes, según DGI.",self.pack.itbms.monthly_due_day),false),
   ItbmsFrequency::Quarterly=>("Trimestral".to_owned(),"Liquidación trimestral para profesionales independientes elegibles; verificar la fecha exacta en el calendario DGI aplicable.".to_owned(),true),
   ItbmsFrequency::None=>("No configurada".to_owned(),"Perfil inconsistente; revisar periodicidad de ITBMS.".to_owned(),true),
  };
            obligations.push(FiscalObligation {
                tax_type: "itbms".into(),
                label: "Declaración jurada de ITBMS".into(),
                form_code: self.pack.itbms.form_code.clone(),
                period_label: period,
                due_rule,
                status: "por_preparar".into(),
                requires_calendar_verification: verify,
            });
        }
        Ok(obligations)
    }

    pub fn save_profile(&self, mut p: FiscalProfile) -> Result<(), FiscalApplicationError> {
        p.rule_set_version = self.pack.metadata.version.clone();
        self.repo.save_fiscal_profile(&p)?;
        Ok(())
    }
    pub fn prepare_income_tax(
        &self,
        organization_id: &str,
        from: &str,
        to: &str,
    ) -> Result<TaxPreparation, FiscalApplicationError> {
        let p = self
            .repo
            .fiscal_profile(organization_id)?
            .ok_or(FiscalApplicationError::MissingProfile)?;
        let totals =
            self.repo
                .mapping_totals(organization_id, self.pack.metadata.tax_year, from, to)?;
        let get = |cat: &str| {
            totals
                .iter()
                .filter(|x| x.category == cat)
                .map(|x| x.amount_minor)
                .sum::<i64>()
        };
        let ids = |cat: &str| {
            totals
                .iter()
                .filter(|x| x.category == cat)
                .flat_map(|x| x.account_ids.clone())
                .collect::<Vec<_>>()
        };
        let income = get("taxable_income");
        let costs = get("deductible_cost");
        let expenses = get("deductible_expense");
        let deductions = get("deduction");
        let base = (income - costs - expenses - deductions).max(0);
        let (tax, form, rule) = match p.taxpayer_type {
            TaxpayerType::NaturalPerson => (
                natural_tax(base, &self.pack.income_tax.natural_person.brackets),
                self.pack.income_tax.natural_person.form_code.clone(),
                "pa.isr.natural.2026",
            ),
            TaxpayerType::LegalEntity => (
                base * self.pack.income_tax.legal_entity.general_rate_basis_points / 10000,
                self.pack.income_tax.legal_entity.form_code.clone(),
                "pa.isr.legal.general.2026",
            ),
        };
        let mut warnings = vec![
            "Preparación para revisión; no sustituye asesoría fiscal ni presentación ante DGI."
                .to_owned(),
        ];
        if ids("taxable_income").is_empty() {
            warnings.push("No hay cuentas mapeadas como ingreso gravable.".to_owned())
        }
        Ok(TaxPreparation {
            tax_type: "income_tax".into(),
            tax_year: self.pack.metadata.tax_year,
            form_code: form,
            rule_set_version: self.pack.metadata.version.clone(),
            gross_income_minor: income,
            deductible_costs_minor: costs,
            deductible_expenses_minor: expenses,
            deductions_minor: deductions,
            taxable_base_minor: base,
            calculated_tax_minor: tax,
            lines: vec![
                TaxLine {
                    label: "Ingresos gravables".into(),
                    amount_minor: income,
                    rule_key: Some(rule.into()),
                    source_account_ids: ids("taxable_income"),
                },
                TaxLine {
                    label: "Costos deducibles".into(),
                    amount_minor: costs,
                    rule_key: None,
                    source_account_ids: ids("deductible_cost"),
                },
                TaxLine {
                    label: "Gastos deducibles".into(),
                    amount_minor: expenses,
                    rule_key: None,
                    source_account_ids: ids("deductible_expense"),
                },
            ],
            warnings,
        })
    }
    pub fn prepare_itbms(
        &self,
        organization_id: &str,
        from: &str,
        to: &str,
    ) -> Result<ItbmsPreparation, FiscalApplicationError> {
        let p = self
            .repo
            .fiscal_profile(organization_id)?
            .ok_or(FiscalApplicationError::MissingProfile)?;
        if !p.itbms_applicable {
            return Ok(ItbmsPreparation {
                tax_year: self.pack.metadata.tax_year,
                form_code: self.pack.itbms.form_code.clone(),
                generated_minor: 0,
                creditable_minor: 0,
                withheld_minor: 0,
                net_payable_minor: 0,
                lines: vec![],
                warnings: vec!["Perfil marcado como no aplicable a ITBMS.".into()],
            });
        }
        let totals =
            self.repo
                .mapping_totals(organization_id, self.pack.metadata.tax_year, from, to)?;
        let get = |cat: &str| {
            totals
                .iter()
                .filter(|x| x.category == cat)
                .map(|x| x.amount_minor)
                .sum::<i64>()
        };
        let ids = |cat: &str| {
            totals
                .iter()
                .filter(|x| x.category == cat)
                .flat_map(|x| x.account_ids.clone())
                .collect::<Vec<_>>()
        };
        let generated = get("itbms_output");
        let credit = get("itbms_input");
        let withheld = get("itbms_withheld");
        Ok(ItbmsPreparation{tax_year:self.pack.metadata.tax_year,form_code:self.pack.itbms.form_code.clone(),generated_minor:generated,creditable_minor:credit,withheld_minor:withheld,net_payable_minor:(generated-credit-withheld).max(0),lines:vec![TaxLine{label:"ITBMS generado".into(),amount_minor:generated,rule_key:Some("pa.itbms.output".into()),source_account_ids:ids("itbms_output")},TaxLine{label:"ITBMS acreditable".into(),amount_minor:credit,rule_key:Some("pa.itbms.input".into()),source_account_ids:ids("itbms_input")}],warnings:vec!["Preparación basada en cuentas mapeadas; revisar clasificación y formulario oficial vigente antes de presentar.".into()]})
    }
}
fn natural_tax(base: i64, brackets: &[Bracket]) -> i64 {
    if base <= 0 {
        return 0;
    }
    for bracket in brackets {
        let lower = bracket.from_exclusive_minor.unwrap_or(0);
        let applies = bracket
            .up_to_minor
            .map(|upper| base <= upper)
            .unwrap_or(true);
        if applies {
            let taxable_in_bracket = (base - lower).max(0);
            return bracket.base_tax_minor.unwrap_or(0)
                + taxable_in_bracket * bracket.rate_basis_points / 10_000;
        }
    }
    0
}
