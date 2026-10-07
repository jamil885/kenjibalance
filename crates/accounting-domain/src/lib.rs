//! Dominio contable puro de Ledgeria.
//!
//! No conoce Tauri, SQLite ni componentes de interfaz. Las invariantes de
//! partida doble y de posting viven aquí y se vuelven a reforzar en la base
//! de datos como defensa en profundidad.

mod account;
mod error;
mod journal;
mod period;
mod reports;

pub use account::{Account, AccountType, NormalBalance};
pub use error::AccountingError;
pub use journal::{EntryKind, EntryStatus, JournalEntry, JournalEntryLine};
pub use period::{AccountingPeriod, PeriodStatus};
pub use reports::{GeneralLedgerReport, GeneralLedgerRow, TrialBalanceRow};

/// Fecha contable en formato ISO `YYYY-MM-DD`.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, serde::Serialize, serde::Deserialize)]
pub struct AccountingDate(String);

impl AccountingDate {
    pub fn parse(value: impl Into<String>) -> Result<Self, AccountingError> {
        let value = value.into();
        if is_valid_iso_date(&value) {
            Ok(Self(value))
        } else {
            Err(AccountingError::InvalidDate(value))
        }
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

impl std::fmt::Display for AccountingDate {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str(&self.0)
    }
}

fn is_valid_iso_date(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() != 10 || bytes[4] != b'-' || bytes[7] != b'-' {
        return false;
    }
    let year = value[0..4].parse::<i32>().ok();
    let month = value[5..7].parse::<u32>().ok();
    let day = value[8..10].parse::<u32>().ok();
    let (Some(year), Some(month), Some(day)) = (year, month, day) else {
        return false;
    };
    if !(1..=12).contains(&month) || day == 0 {
        return false;
    }
    let leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    let max_day = match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if leap => 29,
        2 => 28,
        _ => return false,
    };
    day <= max_day
}

#[cfg(test)]
mod tests {
    use super::AccountingDate;

    #[test]
    fn validates_calendar_dates() {
        assert!(AccountingDate::parse("2028-02-29").is_ok());
        assert!(AccountingDate::parse("2027-02-29").is_err());
        assert!(AccountingDate::parse("2026-13-01").is_err());
    }
}
