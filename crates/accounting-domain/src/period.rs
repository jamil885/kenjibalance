use serde::{Deserialize, Serialize};

use crate::{AccountingDate, AccountingError, EntryKind};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PeriodStatus {
    Open,
    AdjustmentOnly,
    Closed,
}

impl PeriodStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Open => "open",
            Self::AdjustmentOnly => "adjustment_only",
            Self::Closed => "closed",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingPeriod {
    pub id: String,
    pub organization_id: String,
    pub name: String,
    pub starts_on: AccountingDate,
    pub ends_on: AccountingDate,
    pub status: PeriodStatus,
}

impl AccountingPeriod {
    pub fn validate(&self) -> Result<(), AccountingError> {
        if self.id.trim().is_empty() {
            return Err(AccountingError::EmptyIdentifier("period.id"));
        }
        if self.organization_id.trim().is_empty() {
            return Err(AccountingError::EmptyIdentifier("period.organization_id"));
        }
        if self.starts_on > self.ends_on {
            return Err(AccountingError::InvalidPeriodRange);
        }
        Ok(())
    }

    pub fn contains(&self, date: &AccountingDate) -> bool {
        &self.starts_on <= date && date <= &self.ends_on
    }

    pub fn allows(&self, kind: EntryKind) -> bool {
        match self.status {
            PeriodStatus::Open => true,
            PeriodStatus::AdjustmentOnly => {
                matches!(kind, EntryKind::Adjustment | EntryKind::Reversal)
            }
            PeriodStatus::Closed => false,
        }
    }
}
