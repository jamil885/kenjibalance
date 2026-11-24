use ledgeria_reporting_domain::{
    CashFlowRole, CashFlowStatement, EquityStatement, FinancialReportBundle, IncomeStatement,
    StatementOfFinancialPosition,
};
use serde::{Deserialize, Serialize};
use thiserror::Error;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReportRange {
    pub organization_id: String,
    pub from_date: String,
    pub to_date: String,
}
#[derive(Debug, Error)]
#[error("{message}")]
pub struct ReportingRepositoryError {
    pub message: String,
}
impl ReportingRepositoryError {
    pub fn new(v: impl Into<String>) -> Self {
        Self { message: v.into() }
    }
}

pub trait ReportingRepository {
    fn financial_position(
        &self,
        range: &ReportRange,
    ) -> Result<StatementOfFinancialPosition, ReportingRepositoryError>;
    fn income_statement(
        &self,
        range: &ReportRange,
    ) -> Result<IncomeStatement, ReportingRepositoryError>;
    fn cash_flow(&self, range: &ReportRange)
    -> Result<CashFlowStatement, ReportingRepositoryError>;
    fn equity_statement(
        &self,
        range: &ReportRange,
    ) -> Result<EquityStatement, ReportingRepositoryError>;
    fn set_cash_flow_role(
        &self,
        organization_id: &str,
        account_id: &str,
        role: CashFlowRole,
        notes: Option<&str>,
    ) -> Result<(), ReportingRepositoryError>;
}

pub struct ReportingService<R> {
    repository: R,
}
impl<R: ReportingRepository> ReportingService<R> {
    pub fn new(repository: R) -> Self {
        Self { repository }
    }
    pub fn financial_position(
        &self,
        r: &ReportRange,
    ) -> Result<StatementOfFinancialPosition, ReportingRepositoryError> {
        self.repository.financial_position(r)
    }
    pub fn income_statement(
        &self,
        r: &ReportRange,
    ) -> Result<IncomeStatement, ReportingRepositoryError> {
        self.repository.income_statement(r)
    }
    pub fn cash_flow(
        &self,
        r: &ReportRange,
    ) -> Result<CashFlowStatement, ReportingRepositoryError> {
        self.repository.cash_flow(r)
    }
    pub fn equity_statement(
        &self,
        r: &ReportRange,
    ) -> Result<EquityStatement, ReportingRepositoryError> {
        self.repository.equity_statement(r)
    }
    pub fn bundle(
        &self,
        r: &ReportRange,
    ) -> Result<FinancialReportBundle, ReportingRepositoryError> {
        Ok(FinancialReportBundle {
            financial_position: self.financial_position(r)?,
            income_statement: self.income_statement(r)?,
            cash_flow: self.cash_flow(r)?,
            equity_statement: self.equity_statement(r)?,
        })
    }
    pub fn set_cash_flow_role(
        &self,
        org: &str,
        account: &str,
        role: CashFlowRole,
        notes: Option<&str>,
    ) -> Result<(), ReportingRepositoryError> {
        self.repository
            .set_cash_flow_role(org, account, role, notes)
    }
}
