use thiserror::Error;

#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum BankingError {
    #[error("el nombre de la cuenta financiera es obligatorio")]
    EmptyAccountName,
    #[error("el código de moneda debe usar tres letras mayúsculas")]
    InvalidCurrency,
    #[error("el importe del movimiento debe ser mayor que cero")]
    NonPositiveAmount,
    #[error("la descripción del movimiento es obligatoria")]
    EmptyDescription,
    #[error("la fecha inicial de conciliación no puede ser posterior a la fecha final")]
    InvalidReconciliationRange,
    #[error("la conciliación todavía tiene una diferencia de {0} unidades menores")]
    ReconciliationHasDifference(i64),
    #[error("la conciliación contiene movimientos bancarios sin coincidencia contable")]
    ReconciliationHasUnmatchedTransactions,
    #[error("la conciliación ya está completada")]
    ReconciliationAlreadyCompleted,
    #[error("la cuenta contable {0} no es compatible con el tipo de cuenta financiera")]
    LedgerAccountTypeMismatch(String),
    #[error("el movimiento ya está conciliado")]
    TransactionAlreadyReconciled,
    #[error(
        "la línea contable no representa el mismo importe/dirección que el movimiento bancario"
    )]
    MatchAmountMismatch,
    #[error("el lote de importación no se encuentra en estado de vista previa")]
    ImportBatchNotPreviewable,
    #[error("no se seleccionaron filas válidas para importar")]
    NoRowsSelected,
}
