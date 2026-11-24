use std::collections::HashMap;

use serde::{Deserialize, Serialize};

use crate::{Account, AccountingDate, AccountingError, AccountingPeriod};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum EntryStatus {
    Draft,
    Posted,
    Reversed,
}

impl EntryStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Draft => "draft",
            Self::Posted => "posted",
            Self::Reversed => "reversed",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum EntryKind {
    Ordinary,
    Adjustment,
    Reversal,
    Opening,
    Closing,
}

impl EntryKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Ordinary => "ordinary",
            Self::Adjustment => "adjustment",
            Self::Reversal => "reversal",
            Self::Opening => "opening",
            Self::Closing => "closing",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct JournalEntryLine {
    pub id: String,
    pub account_id: String,
    pub description: Option<String>,
    pub debit_minor: i64,
    pub credit_minor: i64,
    pub currency_code: String,
}

impl JournalEntryLine {
    pub fn validate_shape(&self, index: usize) -> Result<(), AccountingError> {
        if self.debit_minor < 0 || self.credit_minor < 0 {
            return Err(AccountingError::NegativeJournalAmount(index));
        }
        if self.debit_minor > 0 && self.credit_minor > 0 {
            return Err(AccountingError::LineHasDebitAndCredit(index));
        }
        if self.debit_minor == 0 && self.credit_minor == 0 {
            return Err(AccountingError::EmptyJournalLine(index));
        }
        if self.currency_code.len() != 3
            || !self.currency_code.bytes().all(|b| b.is_ascii_uppercase())
        {
            return Err(AccountingError::InvalidCurrency);
        }
        Ok(())
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct JournalEntry {
    pub id: String,
    pub organization_id: String,
    pub period_id: String,
    pub entry_number: Option<i64>,
    pub date: AccountingDate,
    pub description: String,
    pub kind: EntryKind,
    pub status: EntryStatus,
    pub base_currency: String,
    pub reversal_of_entry_id: Option<String>,
    pub created_by: String,
    pub lines: Vec<JournalEntryLine>,
}

impl JournalEntry {
    pub fn validate_draft(&self) -> Result<(), AccountingError> {
        if self.status != EntryStatus::Draft {
            return Err(AccountingError::EntryNotDraft);
        }
        if self.id.trim().is_empty() {
            return Err(AccountingError::EmptyIdentifier("journal_entry.id"));
        }
        if self.organization_id.trim().is_empty() {
            return Err(AccountingError::EmptyIdentifier(
                "journal_entry.organization_id",
            ));
        }
        if self.base_currency.len() != 3
            || !self.base_currency.bytes().all(|b| b.is_ascii_uppercase())
        {
            return Err(AccountingError::InvalidCurrency);
        }
        if self.lines.len() < 2 {
            return Err(AccountingError::TooFewJournalLines);
        }
        for (index, line) in self.lines.iter().enumerate() {
            line.validate_shape(index + 1)?;
            if line.currency_code != self.base_currency {
                return Err(AccountingError::CurrencyMismatch(
                    self.base_currency.clone(),
                ));
            }
        }
        Ok(())
    }

    pub fn totals(&self) -> Result<(i64, i64), AccountingError> {
        self.lines
            .iter()
            .try_fold((0_i64, 0_i64), |(debit, credit), line| {
                let debit = debit
                    .checked_add(line.debit_minor)
                    .ok_or(AccountingError::AmountOverflow)?;
                let credit = credit
                    .checked_add(line.credit_minor)
                    .ok_or(AccountingError::AmountOverflow)?;
                Ok((debit, credit))
            })
    }

    pub fn validate_for_posting(
        &self,
        period: &AccountingPeriod,
        accounts: &[Account],
    ) -> Result<(), AccountingError> {
        self.validate_draft()?;
        period.validate()?;
        if period.organization_id != self.organization_id
            || period.id != self.period_id
            || !period.contains(&self.date)
        {
            return Err(AccountingError::EntryOutsidePeriod);
        }
        if !period.allows(self.kind) {
            return Err(AccountingError::PeriodDoesNotAllowPosting);
        }

        let (debit_minor, credit_minor) = self.totals()?;
        if debit_minor <= 0 || debit_minor != credit_minor {
            return Err(AccountingError::UnbalancedEntry {
                debit_minor,
                credit_minor,
            });
        }

        let account_map: HashMap<&str, &Account> = accounts
            .iter()
            .map(|account| (account.id.as_str(), account))
            .collect();
        for line in &self.lines {
            let account = account_map
                .get(line.account_id.as_str())
                .ok_or_else(|| AccountingError::AccountMissing(line.account_id.clone()))?;
            if account.organization_id != self.organization_id {
                return Err(AccountingError::AccountOrganizationMismatch(
                    account.id.clone(),
                ));
            }
            if !account.is_active {
                return Err(AccountingError::AccountInactive(account.id.clone()));
            }
            if !account.is_postable {
                return Err(AccountingError::AccountNotPostable(account.id.clone()));
            }
        }
        Ok(())
    }

    pub fn reversed_copy(
        &self,
        new_entry_id: String,
        new_line_ids: Vec<String>,
        period_id: String,
        date: AccountingDate,
        created_by: String,
        description: String,
    ) -> Result<Self, AccountingError> {
        if self.status != EntryStatus::Posted {
            return Err(AccountingError::EntryNotPosted);
        }
        if new_line_ids.len() != self.lines.len() {
            return Err(AccountingError::TooFewJournalLines);
        }
        let lines = self
            .lines
            .iter()
            .zip(new_line_ids)
            .map(|(line, id)| JournalEntryLine {
                id,
                account_id: line.account_id.clone(),
                description: line.description.clone(),
                debit_minor: line.credit_minor,
                credit_minor: line.debit_minor,
                currency_code: line.currency_code.clone(),
            })
            .collect();

        Ok(Self {
            id: new_entry_id,
            organization_id: self.organization_id.clone(),
            period_id,
            entry_number: None,
            date,
            description,
            kind: EntryKind::Reversal,
            status: EntryStatus::Draft,
            base_currency: self.base_currency.clone(),
            reversal_of_entry_id: Some(self.id.clone()),
            created_by,
            lines,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{AccountType, NormalBalance, PeriodStatus};

    fn account(id: &str, active: bool, postable: bool) -> Account {
        Account {
            id: id.to_owned(),
            organization_id: "org".to_owned(),
            code: id.to_owned(),
            name: id.to_owned(),
            parent_account_id: None,
            account_type: AccountType::Asset,
            normal_balance: NormalBalance::Debit,
            is_postable: postable,
            is_active: active,
        }
    }

    fn period(status: PeriodStatus) -> AccountingPeriod {
        AccountingPeriod {
            id: "period".to_owned(),
            organization_id: "org".to_owned(),
            name: "2026".to_owned(),
            starts_on: AccountingDate::parse("2026-01-01").unwrap(),
            ends_on: AccountingDate::parse("2026-12-31").unwrap(),
            status,
        }
    }

    fn draft(kind: EntryKind, debit: i64, credit: i64) -> JournalEntry {
        JournalEntry {
            id: "je".to_owned(),
            organization_id: "org".to_owned(),
            period_id: "period".to_owned(),
            entry_number: None,
            date: AccountingDate::parse("2026-05-05").unwrap(),
            description: "Prueba".to_owned(),
            kind,
            status: EntryStatus::Draft,
            base_currency: "USD".to_owned(),
            reversal_of_entry_id: None,
            created_by: "user".to_owned(),
            lines: vec![
                JournalEntryLine {
                    id: "l1".to_owned(),
                    account_id: "cash".to_owned(),
                    description: None,
                    debit_minor: debit,
                    credit_minor: 0,
                    currency_code: "USD".to_owned(),
                },
                JournalEntryLine {
                    id: "l2".to_owned(),
                    account_id: "income".to_owned(),
                    description: None,
                    debit_minor: 0,
                    credit_minor: credit,
                    currency_code: "USD".to_owned(),
                },
            ],
        }
    }

    #[test]
    fn balanced_entry_is_valid_for_posting() {
        let entry = draft(EntryKind::Ordinary, 50_000, 50_000);
        let accounts = vec![account("cash", true, true), account("income", true, true)];
        assert!(
            entry
                .validate_for_posting(&period(PeriodStatus::Open), &accounts)
                .is_ok()
        );
    }

    #[test]
    fn unbalanced_entry_is_rejected() {
        let entry = draft(EntryKind::Ordinary, 50_000, 49_999);
        let accounts = vec![account("cash", true, true), account("income", true, true)];
        assert!(matches!(
            entry.validate_for_posting(&period(PeriodStatus::Open), &accounts),
            Err(AccountingError::UnbalancedEntry { .. })
        ));
    }

    #[test]
    fn adjustment_only_period_rejects_ordinary_posting() {
        let entry = draft(EntryKind::Ordinary, 100, 100);
        let accounts = vec![account("cash", true, true), account("income", true, true)];
        assert_eq!(
            entry.validate_for_posting(&period(PeriodStatus::AdjustmentOnly), &accounts),
            Err(AccountingError::PeriodDoesNotAllowPosting)
        );
    }

    #[test]
    fn inactive_account_is_rejected() {
        let entry = draft(EntryKind::Ordinary, 100, 100);
        let accounts = vec![account("cash", false, true), account("income", true, true)];
        assert!(matches!(
            entry.validate_for_posting(&period(PeriodStatus::Open), &accounts),
            Err(AccountingError::AccountInactive(_))
        ));
    }

    #[test]
    fn total_overflow_is_rejected() {
        let mut entry = draft(EntryKind::Ordinary, i64::MAX, i64::MAX);
        entry.lines.push(JournalEntryLine {
            id: "l3".to_owned(),
            account_id: "cash".to_owned(),
            description: None,
            debit_minor: 1,
            credit_minor: 0,
            currency_code: "USD".to_owned(),
        });
        assert_eq!(entry.totals(), Err(AccountingError::AmountOverflow));
    }
}
