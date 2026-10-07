use std::path::PathBuf;

use ledgeria_reporting_application::{ReportRange, ReportingRepository, ReportingRepositoryError};
use ledgeria_reporting_domain::{
    CashFlowRole, CashFlowStatement, EquityStatement, IncomeStatement,
    StatementOfFinancialPosition, StatementRow,
};
use rusqlite::{params, Connection};

use crate::open_configured;

pub struct SqliteReportingRepository {
    path: PathBuf,
}

impl SqliteReportingRepository {
    pub fn new(path: PathBuf) -> Self {
        Self { path }
    }

    fn connection(&self) -> Result<Connection, ReportingRepositoryError> {
        open_configured(&self.path).map_err(err)
    }
}

fn err(e: impl std::fmt::Display) -> ReportingRepositoryError {
    ReportingRepositoryError::new(e.to_string())
}

#[derive(Clone, Copy)]
enum BalanceWindow {
    Period,
    BeforePeriod,
    AsOf,
}

fn statement_rows(
    connection: &Connection,
    range: &ReportRange,
    types: &[&str],
    window: BalanceWindow,
) -> Result<Vec<(String, StatementRow)>, ReportingRepositoryError> {
    let placeholders = types
        .iter()
        .map(|account_type| format!("'{}'", account_type))
        .collect::<Vec<_>>()
        .join(",");

    let date_predicate = match window {
        BalanceWindow::Period => "e.entry_date BETWEEN ?2 AND ?3",
        BalanceWindow::BeforePeriod => "e.entry_date < ?2 AND ?2 <= ?3",
        BalanceWindow::AsOf => "e.entry_date <= ?3 AND ?2 <= ?3",
    };

    let sql = format!(
        "SELECT a.account_type, a.id, a.code, a.name, a.normal_balance, \
                COALESCE(SUM(l.debit_minor), 0), COALESCE(SUM(l.credit_minor), 0) \
         FROM accounts a \
         JOIN journal_entry_lines l \
           ON l.organization_id = a.organization_id AND l.account_id = a.id \
         JOIN journal_entries e \
           ON e.organization_id = l.organization_id AND e.id = l.journal_entry_id \
         WHERE a.organization_id = ?1 \
           AND a.account_type IN ({}) \
           AND e.status IN ('posted', 'reversed') \
           AND {} \
         GROUP BY a.account_type, a.id, a.code, a.name, a.normal_balance \
         ORDER BY a.code COLLATE NOCASE",
        placeholders, date_predicate
    );

    let mut statement = connection.prepare(&sql).map_err(err)?;
    let rows = statement
        .query_map(
            params![range.organization_id, range.from_date, range.to_date],
            |row| {
                let account_type: String = row.get(0)?;
                let normal_balance: String = row.get(4)?;
                let debit_minor: i64 = row.get(5)?;
                let credit_minor: i64 = row.get(6)?;
                let amount_minor = if normal_balance == "debit" {
                    debit_minor - credit_minor
                } else {
                    credit_minor - debit_minor
                };

                Ok((
                    account_type,
                    StatementRow {
                        account_id: row.get(1)?,
                        account_code: row.get(2)?,
                        account_name: row.get(3)?,
                        amount_minor,
                    },
                ))
            },
        )
        .map_err(err)?;

    rows.map(|row| row.map_err(err)).collect()
}

impl ReportingRepository for SqliteReportingRepository {
    fn financial_position(
        &self,
        range: &ReportRange,
    ) -> Result<StatementOfFinancialPosition, ReportingRepositoryError> {
        let connection = self.connection()?;
        // A balance sheet is an as-of report. Opening balances from before the selected
        // display range remain part of the statement and must never be discarded.
        let rows = statement_rows(
            &connection,
            range,
            &["asset", "liability", "equity", "income", "cost", "expense"],
            BalanceWindow::AsOf,
        )?;

        let mut assets = Vec::new();
        let mut liabilities = Vec::new();
        let mut equity = Vec::new();
        let (mut income, mut costs, mut expenses) = (0_i64, 0_i64, 0_i64);

        for (account_type, row) in rows {
            match account_type.as_str() {
                "asset" => assets.push(row),
                "liability" => liabilities.push(row),
                "equity" => equity.push(row),
                "income" => income += row.amount_minor,
                "cost" => costs += row.amount_minor,
                "expense" => expenses += row.amount_minor,
                _ => {}
            }
        }

        // Until a formal closing entry transfers results to retained earnings, the
        // unclosed temporary-account balance participates in equity for the equation.
        let current_result_minor = income - costs - expenses;
        let total_assets_minor = assets.iter().map(|row| row.amount_minor).sum();
        let total_liabilities_minor = liabilities.iter().map(|row| row.amount_minor).sum();
        let permanent_equity_minor: i64 = equity.iter().map(|row| row.amount_minor).sum();
        let total_equity_minor = permanent_equity_minor + current_result_minor;

        Ok(StatementOfFinancialPosition {
            organization_id: range.organization_id.clone(),
            from_date: range.from_date.clone(),
            to_date: range.to_date.clone(),
            assets,
            liabilities,
            equity,
            current_result_minor,
            total_assets_minor,
            total_liabilities_minor,
            total_equity_minor,
            equation_difference_minor: total_assets_minor
                - total_liabilities_minor
                - total_equity_minor,
        })
    }

    fn income_statement(
        &self,
        range: &ReportRange,
    ) -> Result<IncomeStatement, ReportingRepositoryError> {
        let connection = self.connection()?;
        let rows = statement_rows(
            &connection,
            range,
            &["income", "cost", "expense"],
            BalanceWindow::Period,
        )?;

        let (mut income, mut costs, mut expenses) = (Vec::new(), Vec::new(), Vec::new());
        for (account_type, row) in rows {
            match account_type.as_str() {
                "income" => income.push(row),
                "cost" => costs.push(row),
                "expense" => expenses.push(row),
                _ => {}
            }
        }

        let total_income_minor = income.iter().map(|row| row.amount_minor).sum();
        let total_costs_minor = costs.iter().map(|row| row.amount_minor).sum();
        let total_expenses_minor = expenses.iter().map(|row| row.amount_minor).sum();

        Ok(IncomeStatement {
            organization_id: range.organization_id.clone(),
            from_date: range.from_date.clone(),
            to_date: range.to_date.clone(),
            income,
            costs,
            expenses,
            total_income_minor,
            total_costs_minor,
            gross_profit_minor: total_income_minor - total_costs_minor,
            total_expenses_minor,
            result_minor: total_income_minor - total_costs_minor - total_expenses_minor,
        })
    }

    fn cash_flow(
        &self,
        range: &ReportRange,
    ) -> Result<CashFlowStatement, ReportingRepositoryError> {
        let connection = self.connection()?;
        // Only checking/savings/cash accounts are cash equivalents here. Credit cards
        // are liabilities, and "other" may be either asset or liability.
        // If an entry has zero or multiple distinct counterpart classifications we keep
        // it explicitly unclassified instead of selecting an arbitrary line.
        let mut statement = connection
            .prepare(
                "WITH cash_accounts AS ( \
                     SELECT organization_id, ledger_account_id account_id \
                     FROM bank_accounts \
                     WHERE account_type IN ('checking', 'savings', 'cash') \
                 ), entry_cash AS ( \
                     SELECT e.id entry_id, SUM(l.debit_minor - l.credit_minor) cash_delta \
                     FROM journal_entries e \
                     JOIN journal_entry_lines l \
                       ON l.organization_id=e.organization_id AND l.journal_entry_id=e.id \
                     JOIN cash_accounts ca \
                       ON ca.organization_id=l.organization_id AND ca.account_id=l.account_id \
                     WHERE e.organization_id=?1 \
                       AND e.status IN ('posted','reversed') \
                       AND e.entry_date BETWEEN ?2 AND ?3 \
                     GROUP BY e.id \
                 ), counterpart_roles AS ( \
                     SELECT e.id entry_id, r.role \
                     FROM journal_entries e \
                     JOIN journal_entry_lines x \
                       ON x.organization_id=e.organization_id AND x.journal_entry_id=e.id \
                     LEFT JOIN cash_accounts ca \
                       ON ca.organization_id=x.organization_id AND ca.account_id=x.account_id \
                     JOIN cash_flow_account_roles r \
                       ON r.organization_id=x.organization_id AND r.account_id=x.account_id \
                     WHERE e.organization_id=?1 \
                       AND e.status IN ('posted','reversed') \
                       AND e.entry_date BETWEEN ?2 AND ?3 \
                       AND ca.account_id IS NULL \
                     GROUP BY e.id, r.role \
                 ), classified AS ( \
                     SELECT ec.entry_id, ec.cash_delta, \
                            CASE WHEN COUNT(cr.role)=1 THEN MIN(cr.role) ELSE 'unclassified' END role \
                     FROM entry_cash ec \
                     LEFT JOIN counterpart_roles cr ON cr.entry_id=ec.entry_id \
                     GROUP BY ec.entry_id, ec.cash_delta \
                 ) \
                 SELECT role, COALESCE(SUM(cash_delta),0) \
                 FROM classified \
                 GROUP BY role",
            )
            .map_err(err)?;

        let mut rows = statement
            .query(params![range.organization_id, range.from_date, range.to_date])
            .map_err(err)?;
        let (mut operating, mut investing, mut financing, mut unclassified) =
            (0_i64, 0_i64, 0_i64, 0_i64);

        while let Some(row) = rows.next().map_err(err)? {
            let role: String = row.get(0).map_err(err)?;
            let amount_minor: i64 = row.get(1).map_err(err)?;
            match role.as_str() {
                "operating" => operating += amount_minor,
                "investing" => investing += amount_minor,
                "financing" => financing += amount_minor,
                _ => unclassified += amount_minor,
            }
        }

        Ok(CashFlowStatement {
            organization_id: range.organization_id.clone(),
            from_date: range.from_date.clone(),
            to_date: range.to_date.clone(),
            operating_minor: operating,
            investing_minor: investing,
            financing_minor: financing,
            unclassified_minor: unclassified,
            net_change_minor: operating + investing + financing + unclassified,
        })
    }

    fn equity_statement(
        &self,
        range: &ReportRange,
    ) -> Result<EquityStatement, ReportingRepositoryError> {
        let connection = self.connection()?;
        let opening_rows = statement_rows(
            &connection,
            range,
            &["equity"],
            BalanceWindow::BeforePeriod,
        )?;
        let closing_rows = statement_rows(
            &connection,
            range,
            &["equity"],
            BalanceWindow::AsOf,
        )?;

        let opening_permanent_minor: i64 = opening_rows
            .iter()
            .map(|(_, row)| row.amount_minor)
            .sum();
        let accounts = closing_rows
            .into_iter()
            .map(|(_, row)| row)
            .collect::<Vec<_>>();
        let permanent_closing_minor: i64 = accounts.iter().map(|row| row.amount_minor).sum();
        let result_minor = self.income_statement(range)?.result_minor;

        // If prior periods have not yet been formally closed into retained earnings,
        // their temporary-account balances still belong to opening equity.
        let prior_result_rows = statement_rows(
            &connection,
            range,
            &["income", "cost", "expense"],
            BalanceWindow::BeforePeriod,
        )?;
        let mut prior_income = 0_i64;
        let mut prior_costs = 0_i64;
        let mut prior_expenses = 0_i64;
        for (account_type, row) in prior_result_rows {
            match account_type.as_str() {
                "income" => prior_income += row.amount_minor,
                "cost" => prior_costs += row.amount_minor,
                "expense" => prior_expenses += row.amount_minor,
                _ => {}
            }
        }
        let prior_unclosed_result_minor = prior_income - prior_costs - prior_expenses;
        let opening_equity_minor = opening_permanent_minor + prior_unclosed_result_minor;

        let contributions_minor: i64 = connection
            .query_row(
                "SELECT COALESCE(SUM(amount_minor),0) \
                 FROM equity_movements \
                 WHERE organization_id=?1 \
                   AND movement_type IN ('contribution','capital') \
                   AND movement_date BETWEEN ?2 AND ?3",
                params![range.organization_id, range.from_date, range.to_date],
                |row| row.get(0),
            )
            .map_err(err)?;
        let withdrawals_minor: i64 = connection
            .query_row(
                "SELECT COALESCE(SUM(amount_minor),0) \
                 FROM equity_movements \
                 WHERE organization_id=?1 \
                   AND movement_type='withdrawal' \
                   AND movement_date BETWEEN ?2 AND ?3",
                params![range.organization_id, range.from_date, range.to_date],
                |row| row.get(0),
            )
            .map_err(err)?;

        Ok(EquityStatement {
            organization_id: range.organization_id.clone(),
            from_date: range.from_date.clone(),
            to_date: range.to_date.clone(),
            accounts,
            opening_equity_minor,
            contributions_minor,
            withdrawals_minor,
            result_minor,
            closing_equity_minor: permanent_closing_minor + prior_unclosed_result_minor + result_minor,
        })
    }

    fn set_cash_flow_role(
        &self,
        organization_id: &str,
        account_id: &str,
        role: CashFlowRole,
        notes: Option<&str>,
    ) -> Result<(), ReportingRepositoryError> {
        self.connection()?
            .execute(
                "INSERT INTO cash_flow_account_roles(organization_id,account_id,role,notes) \
                 VALUES(?1,?2,?3,?4) \
                 ON CONFLICT(organization_id,account_id) DO UPDATE SET \
                    role=excluded.role, \
                    notes=excluded.notes, \
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')",
                params![organization_id, account_id, role.as_str(), notes],
            )
            .map_err(err)?;
        Ok(())
    }
}
