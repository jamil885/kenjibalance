use thiserror::Error;

#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum AccountingError {
    #[error("identificador vacío: {0}")]
    EmptyIdentifier(&'static str),
    #[error("fecha contable inválida: {0}")]
    InvalidDate(String),
    #[error("código de cuenta inválido")]
    InvalidAccountCode,
    #[error("nombre de cuenta vacío")]
    EmptyAccountName,
    #[error("la moneda debe utilizar un código ISO de tres letras")]
    InvalidCurrency,
    #[error("un asiento debe contener al menos dos líneas")]
    TooFewJournalLines,
    #[error("la línea {0} no puede tener débito y crédito simultáneamente")]
    LineHasDebitAndCredit(usize),
    #[error("la línea {0} debe tener débito o crédito mayor que cero")]
    EmptyJournalLine(usize),
    #[error("la línea {0} contiene un importe negativo")]
    NegativeJournalAmount(usize),
    #[error("el total monetario del asiento excede el rango permitido")]
    AmountOverflow,
    #[error("el asiento no cuadra: débito={debit_minor}, crédito={credit_minor}")]
    UnbalancedEntry { debit_minor: i64, credit_minor: i64 },
    #[error("todas las líneas del asiento deben usar la moneda base {0}")]
    CurrencyMismatch(String),
    #[error("el período no contiene la fecha del asiento")]
    EntryOutsidePeriod,
    #[error("el período no permite este tipo de contabilización")]
    PeriodDoesNotAllowPosting,
    #[error("cuenta inexistente en el contexto de posting: {0}")]
    AccountMissing(String),
    #[error("la cuenta está desactivada: {0}")]
    AccountInactive(String),
    #[error("la cuenta no admite movimientos: {0}")]
    AccountNotPostable(String),
    #[error("la cuenta pertenece a otra organización: {0}")]
    AccountOrganizationMismatch(String),
    #[error("el asiento no está en estado borrador")]
    EntryNotDraft,
    #[error("solo un asiento contabilizado puede revertirse")]
    EntryNotPosted,
    #[error("el período inicial debe terminar en o después de la fecha inicial")]
    InvalidPeriodRange,
}
